from flask import Flask, render_template, redirect, url_for, request, flash, Response, jsonify, session
from flask_pymongo import PyMongo
from flask_bcrypt import Bcrypt
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from bson import ObjectId
from functools import wraps
import datetime
from datetime import datetime, timedelta
import io
import csv
from bson import ObjectId
from bson.errors import InvalidId

def safe_objectid(id_value):
    """Safely return ObjectId if valid, otherwise return string as-is."""
    try:
        return ObjectId(id_value)
    except (InvalidId, TypeError):
        return id_value

app = Flask(__name__)
app.config.from_object("config.Config")

# Setup
mongo = PyMongo(app)
bcrypt = Bcrypt(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

# ------------------------
# MongoDB Collections
# ------------------------
users_col = mongo.db.users
families_col = mongo.db.families
resources_col = mongo.db.resources
distributions_col = mongo.db.distributions
evac_centers_col = mongo.db.evac_centers
requests_col = mongo.db.requests
sync_logs_col = mongo.db.sync_logs
donations_col = mongo.db.donations
# If you have health_reports or other collections, add them here

# ------------------------
# User class for Flask-Login
# ------------------------
class User(UserMixin):
    def __init__(self, user_data):
        self.id = str(user_data["_id"])
        self.username = user_data.get("username", "")
        self.role = user_data.get("role", "")

@login_manager.user_loader
def load_user(user_id):
    try:
        user_data = users_col.find_one({"_id": ObjectId(user_id)})
        if user_data:
            return User(user_data)
    except Exception:
        return None
    return None

# ------------------------
# Role-Based Access Control
# ------------------------
def role_required(*roles):
    def wrapper(fn):
        @wraps(fn)
        def decorated_view(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if current_user.role not in roles:
                flash("You do not have permission to access this page.", "danger")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return decorated_view
    return wrapper

# ------------------------
# Routes
# ------------------------
@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))

# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = users_col.find_one({"username": username})
        if user and bcrypt.check_password_hash(user.get("password", ""), password):
            login_user(User(user))
            flash("Login successful!", "success")

            # redirect based on role (both go to dashboard in this app,
            # but sidebar/menu will differ based on current_user.role)
            return redirect(url_for("dashboard"))
        else:
            flash("Invalid username or password!", "danger")
    return render_template("login.html")

# REGISTER
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        raw_password = request.form.get("password", "")
        role = request.form.get("role", "").strip().lower()  # admin, barangay

        # validate role
        if role not in ["admin", "barangay"]:
            flash("Invalid role selected!", "danger")
            return redirect(url_for("register"))

        # check if username already exists
        existing_user = users_col.find_one({"username": username})
        if existing_user:
            flash("Username already exists. Please choose another.", "danger")
            return redirect(url_for("register"))

        # hash password
        password = bcrypt.generate_password_hash(raw_password).decode("utf-8")

        users_col.insert_one({
            "username": username,
            "password": password,
            "role": role
        })

        flash("User registered successfully!", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


# ------------------------
# DASHBOARD with Statistics
# ------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    try:
        # Basic counts
        total_families = families_col.count_documents({})

        # Families currently in evacuation (fields can be adjusted based on your schema)
        families_in_evac = families_col.count_documents({
            "status": {"$in": ["evacuated", "in_center"]}
        })

        # Total resources quantity (safe sum with default 0)
        total_resources = sum(int(r.get("quantity", 0)) for r in resources_col.find())

        # Available relief packs specifically
        available_relief = sum(int(r.get("quantity", 0)) for r in resources_col.find({
            "type": {"$in": ["relief_pack", "relief pack", "Relief Pack"]}
        }))

        # Distributions count
        total_distributions = distributions_col.count_documents({})

        # Relief packs distributed today
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = today_start + timedelta(days=1)

        relief_distributed_today = sum(int(d.get("quantity", 0)) for d in distributions_col.find({
            "resource_type": {"$in": ["relief_pack", "relief pack", "Relief Pack"]},
            "distributed_at": {"$gte": today_start, "$lt": today_end}
        }))

        # Evacuation centers summary
        centers = list(evac_centers_col.find())
        total_centers = len(centers)
        total_capacity = sum(int(c.get("capacity", 0)) for c in centers)
        total_occupancy = sum(int(c.get("current_occupancy", 0)) for c in centers)

        # Centers status breakdown
        centers_open = len([c for c in centers if c.get("status") == "open"])
        centers_full = len([c for c in centers if c.get("status") == "full"])
        centers_closed = len([c for c in centers if c.get("status") == "closed"])

        # Calculate capacity percentage
        capacity_percentage = round((total_occupancy / total_capacity * 100) if total_capacity > 0 else 0, 1)

        # Pending requests (role-based)
        pending_requests = 0
        if getattr(current_user, "role", "") == "barangay":
            pending_requests = requests_col.count_documents({
                "requested_by": current_user.username,
                "status": "Pending"
            })
        else:
            pending_requests = requests_col.count_documents({"status": "Pending"})

        # Health alerts (placeholder)
        health_alerts = 0
        health_alert_types = []

        # Total individuals (sum of family sizes)
        total_individuals = sum(int(f.get("family_size", 1)) for f in families_col.find({}, {"family_size": 1}))

        # Calculate relief days remaining (simple estimate)
        avg_daily_consumption = max(relief_distributed_today, 1)
        relief_days = available_relief // avg_daily_consumption if avg_daily_consumption > 0 else 0

        # Chart data preparation
        chart_data = prepare_chart_data(centers)

        # Active alerts
        alerts = generate_active_alerts(centers, resources_col)

        # Low supply alerts (threshold = 20)
        low_supplies = list(resources_col.find({"quantity": {"$lt": 20}}))

        # Recent activities
        recent_activities = get_recent_activities()

        return render_template(
            "dashboard.html",
            username=current_user.username,
            role=current_user.role,
            total_families=total_families,
            families_in_evac=families_in_evac,
            total_resources=total_resources,
            available_relief=available_relief,
            total_distributions=total_distributions,
            relief_distributed_today=relief_distributed_today,
            total_centers=total_centers,
            total_capacity=total_capacity,
            total_occupancy=total_occupancy,
            centers_open=centers_open,
            centers_full=centers_full,
            centers_closed=centers_closed,
            capacity_percentage=capacity_percentage,
            pending_requests=pending_requests,
            health_alerts=health_alerts,
            health_alert_types=health_alert_types,
            total_individuals=total_individuals,
            relief_days=relief_days,
            alerts=alerts,
            low_supplies=low_supplies,
            recent_activities=recent_activities,
            **chart_data,
            centers=centers
        )

    except Exception as e:
        print(f"Dashboard error: {e}")
        # fallback default values
        return render_template(
            "dashboard.html",
            username=getattr(current_user, 'username', 'Unknown'),
            role=getattr(current_user, 'role', 'user'),
            total_families=0,
            families_in_evac=0,
            total_resources=0,
            available_relief=0,
            total_distributions=0,
            relief_distributed_today=0,
            total_centers=0,
            total_capacity=0,
            total_occupancy=0,
            centers_open=0,
            centers_full=0,
            centers_closed=0,
            capacity_percentage=0,
            pending_requests=0,
            health_alerts=0,
            health_alert_types=[],
            total_individuals=0,
            relief_days=0,
            evacuees_labels=[],
            evacuees_data=[],
            inventory_data=[0, 0],
            vulnerable_data=[0, 0, 0, 0],
            weekly_data=[0] * 7,
            weekly_labels=['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
            alerts=[],
            low_supplies=[],
            recent_activities=[],
            centers=[]
        )


def prepare_chart_data(centers):
    chart_data = {}

    # Evacuees per center data
    center_names = []
    center_occupancy = []
    for center in centers[:10]:
        center_names.append(center.get("name", "Unknown"))
        center_occupancy.append(int(center.get("current_occupancy", 0)))

    chart_data['evacuees_labels'] = center_names
    chart_data['evacuees_data'] = center_occupancy

    # Inventory remaining vs distributed
    total_available = sum(int(r.get("quantity", 0)) for r in resources_col.find())
    total_distributed = distributions_col.count_documents({})  # can be replaced with sum of quantities

    chart_data['inventory_data'] = [total_available, total_distributed]

    # Vulnerable groups data
    vulnerable_stats = families_col.aggregate([
        {
            "$group": {
                "_id": None,
                "infants": {"$sum": {"$ifNull": ["$infants", 0]}},
                "elderly": {"$sum": {"$ifNull": ["$elderly", 0]}},
                "pwd": {"$sum": {"$ifNull": ["$pwd", 0]}},
                "pregnant": {"$sum": {"$ifNull": ["$pregnant", 0]}}
            }
        }
    ])

    vulnerable_result = list(vulnerable_stats)
    if vulnerable_result:
        stats = vulnerable_result[0]
        chart_data['vulnerable_data'] = [
            stats.get("infants", 0),
            stats.get("elderly", 0),
            stats.get("pwd", 0),
            stats.get("pregnant", 0)
        ]
    else:
        chart_data['vulnerable_data'] = [0, 0, 0, 0]

    # Weekly relief distribution data
    weekly_data = []
    weekly_labels = []

    for i in range(7):
        date = datetime.now() - timedelta(days=i)
        day_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        day_name = date.strftime('%a')

        daily_count = sum(int(d.get("quantity", 0)) for d in distributions_col.find({
            "distributed_at": {"$gte": day_start, "$lt": day_end}
        }))

        weekly_data.insert(0, daily_count)
        weekly_labels.insert(0, day_name)

    chart_data['weekly_data'] = weekly_data
    chart_data['weekly_labels'] = weekly_labels

    return chart_data


def generate_active_alerts(centers, resources_collection):
    alerts = []

    for center in centers:
        try:
            capacity = int(center.get("capacity", 0))
            occupancy = int(center.get("current_occupancy", 0))
        except Exception:
            capacity = 0
            occupancy = 0

        if capacity > 0 and occupancy >= capacity * 0.9:
            percentage = (occupancy / capacity) * 100
            alert_type = 'critical' if percentage >= 100 else 'warning'
            alerts.append({
                'type': alert_type,
                'title': 'Overcrowding Alert',
                'message': f"{center.get('name', 'Unknown Center')} is at {percentage:.0f}% capacity",
                'timestamp': datetime.now().strftime('%H:%M')
            })

    # Low stock alerts
    low_stock_items = resources_collection.find({"quantity": {"$lt": 20}})
    for item in low_stock_items:
        alerts.append({
            'type': 'warning',
            'title': 'Low Stock Alert',
            'message': f"{item.get('type', 'Unknown Item')}: Only {item.get('quantity', 0)} remaining",
            'timestamp': datetime.now().strftime('%H:%M')
        })

    priority_order = {'critical': 0, 'warning': 1, 'info': 2}
    alerts.sort(key=lambda x: priority_order.get(x['type'], 3))

    return alerts[:10]


def get_recent_activities():
    recent_distributions = list(distributions_col.find().sort("distributed_at", -1).limit(5))
    recent_requests = list(requests_col.find().sort("created_at", -1).limit(5))

    recent_activities = []

    for d in recent_distributions:
        recent_activities.append({
            "type": "distribution",
            "resource": d.get("resource_type", "Unknown"),
            "quantity": d.get("quantity", 0),
            "unit": d.get("unit", ""),
            "by": d.get("distributed_by", "N/A"),
            "time": d.get("distributed_at")
        })

    for r in recent_requests:
        resources_text = ", ".join([
            f"{res.get('quantity', 0)} {res.get('unit', '')} {res.get('type', '')}"
            for res in r.get("resources", [])
        ])
        recent_activities.append({
            "type": "request",
            "resource": resources_text if resources_text else "N/A",
            "by": r.get("requested_by", "N/A"),
            "status": r.get("status", "Unknown"),
            "time": r.get("created_at")
        })

    recent_activities = sorted(
        recent_activities,
        key=lambda x: x["time"] or datetime.min,
        reverse=True
    )[:5]

    return recent_activities


# API Endpoints for AJAX updates
@app.route('/api/dashboard/refresh')
@login_required
def refresh_dashboard_data():
    try:
        stats = get_dashboard_stats()
        chart_data = prepare_chart_data(list(evac_centers_col.find()))
        alerts = generate_active_alerts(list(evac_centers_col.find()), resources_col)

        return jsonify({
            'success': True,
            'data': {
                **stats,
                **chart_data,
                'alerts': alerts,
                'last_updated': datetime.now().strftime('%H:%M:%S')
            }
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


def get_dashboard_stats():
    return {
        'total_families': families_col.count_documents({}),
        'families_in_evac': families_col.count_documents({"status": {"$in": ["evacuated", "in_center"]}}),
        'pending_requests': requests_col.count_documents({"status": "Pending"}),
        'health_alerts': 0,
        'relief_distributed_today': get_todays_relief_distribution()
    }


def get_todays_relief_distribution():
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = today_start + timedelta(days=1)

    return sum(int(d.get("quantity", 0)) for d in distributions_col.find({
        "resource_type": {"$in": ["relief_pack", "relief pack", "Relief Pack"]},
        "distributed_at": {"$gte": today_start, "$lt": today_end}
    }))


# LOGOUT
@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# ------------------------
# Families CRUD
# ------------------------
# ================================================================================================================================================================================================

# FAMILIES CRUD ROUTES - UPDATED
# ================================================================================================================================================================================================


@app.route("/families")
@login_required
def families():
    """Display all families with full statistics"""
    family_list = list(families_col.find())
    evacuation_centers = list(evac_centers_col.find())

    # --- Initialize Statistics ---
    total_families = len(family_list)
    total_members = 0
    total_children = 0
    total_vulnerable = 0
    active_count = 0
    returned_count = 0
    transferred_count = 0

    # --- Loop through each family ---
    for family in family_list:
        # Count members + head of family
        members = family.get('members', [])
        total_members += len(members) + 1  # +1 for head

        # Count status
        status = family.get('status', 'active')
        if status == 'active' or status == 'Assigned':
            active_count += 1
        elif status == 'returned':
            returned_count += 1
        elif status == 'transferred':
            transferred_count += 1

        # Count children and vulnerable individuals among members
        for member in members:
            # Check age for children (under 12)
            age = member.get('age', 0)
            try:
                age = int(age)
                if age < 12:
                    total_children += 1
            except (ValueError, TypeError):
                pass

            # Check vulnerable status
            vulnerable_status = member.get('vulnerable', 'None')
            if vulnerable_status and vulnerable_status != 'None':
                total_vulnerable += 1

        # Also check head of family age for children count
        head_age = family.get('head_age', 0)
        try:
            head_age = int(head_age)
            if head_age < 12:
                total_children += 1
        except (ValueError, TypeError):
            pass

    # --- Render Template ---
    return render_template(
        "families.html",
        families=family_list,
        evacuation_centers=evacuation_centers,
        total_families=total_families,
        total_members=total_members,
        total_children=total_children,
        total_vulnerable=total_vulnerable,
        active_count=active_count,
        returned_count=returned_count,
        transferred_count=transferred_count
    )


@app.route("/families/view/<id>")
@login_required
def view_family(id):
    """View full family details on a dedicated page"""
    try:
        family = families_col.find_one({"_id": ObjectId(id)})
        if not family:
            flash("❌ Family not found!", "error")
            return redirect(url_for("families"))

        # Convert ObjectId to string for template
        family['_id'] = str(family['_id'])
        
        # Ensure all required fields exist with defaults
        family.setdefault('family_id', f"FAM-{family['_id'][-4:]}")
        family.setdefault('family_name', 'N/A')
        family.setdefault('head_of_family', 'N/A')
        family.setdefault('head_age', '')
        family.setdefault('head_gender', '')
        family.setdefault('contact', '')
        family.setdefault('address', 'N/A')
        family.setdefault('purok', '')
        family.setdefault('barangay', '')
        family.setdefault('evac_center', '')
        family.setdefault('assigned_center_name', '')
        family.setdefault('date_registered', '')
        family.setdefault('status', 'active')
        family.setdefault('members', [])
        family.setdefault('evacuation_history', [])
        family.setdefault('relief_history', [])
        family.setdefault('incident_reports', [])

        # Ensure each member has all required fields
        for member in family['members']:
            member.setdefault('name', 'N/A')
            member.setdefault('relationship', '')
            member.setdefault('age', '')
            member.setdefault('gender', '')
            member.setdefault('vulnerable', 'None')
            member.setdefault('child', 'No')

        return render_template("view_family.html", family=family)
        
    except Exception as e:
        flash(f"❌ Error: {str(e)}", "error")
        return redirect(url_for("families"))


@app.route("/families/add", methods=["GET", "POST"])
@login_required
@role_required("admin", "barangay")
def add_family():
    """Add a new family"""
    if request.method == "POST":
        try:
            # Retrieve family info from form
            family_name = request.form.get("family_name", "").strip()
            head_of_family = request.form.get("head_of_family", "").strip()
            head_age = request.form.get("head_age", "")
            head_gender = request.form.get("head_gender", "")
            address = request.form.get("address", "").strip()
            barangay = request.form.get("barangay", "").strip()
            evac_center_id = request.form.get("evac_center", "")
            date_registered = request.form.get("date_registered", "")
            status = request.form.get("status", "active")
            contact = request.form.get("contact", "")

            # Validate required fields
            if not family_name or not head_of_family or not address:
                flash("❌ Please fill in all required fields (Family Name, Head of Family, Address)!", "error")
                return redirect(url_for("add_family"))

            # Retrieve detailed members from form arrays
            member_names = request.form.getlist("member_name[]")
            member_relationships = request.form.getlist("relationship[]")
            member_ages = request.form.getlist("member_age[]")
            member_genders = request.form.getlist("member_gender[]")
            member_vulnerables = request.form.getlist("vulnerable[]")

            # Build members list
            members = []
            for i in range(len(member_names)):
                name = member_names[i].strip()
                if name:  # Only add if name is not empty
                    age = member_ages[i] if i < len(member_ages) else ""
                    vulnerable = member_vulnerables[i] if i < len(member_vulnerables) else "None"
                    
                    # Determine if child based on age (under 12)
                    is_child = "No"
                    try:
                        if age and int(age) < 12:
                            is_child = "Yes"
                    except ValueError:
                        pass

                    members.append({
                        "name": name,
                        "relationship": member_relationships[i] if i < len(member_relationships) else "",
                        "age": age,
                        "gender": member_genders[i] if i < len(member_genders) else "",
                        "child": is_child,
                        "vulnerable": vulnerable
                    })

            # Generate unique family ID and code
            family_count = families_col.count_documents({}) + 1
            family_id = f"FAM-{str(family_count).zfill(4)}"

            # Get evacuation center details if assigned
            evac_center_name = ""
            evacuation_history = []
            
            if evac_center_id:
                center = evac_centers_col.find_one({"_id": safe_objectid(evac_center_id)})
                if center:
                    evac_center_name = center.get("name", "")
                    
                    # Check capacity
                    current_occupancy = center.get("current_occupancy", 0)
                    capacity = center.get("capacity", center.get("max_capacity", 0))
                    
                    if current_occupancy >= capacity:
                        flash("⚠️ Selected evacuation center is full! Family added but not assigned.", "warning")
                        evac_center_id = ""
                        evac_center_name = ""
                    else:
                        # Update center occupancy
                        member_count = len(members) + 1  # +1 for head
                        evac_centers_col.update_one(
                            {"_id": safe_objectid(evac_center_id)},
                            {
                                "$inc": {
                                    "current_occupancy": member_count,
                                    "families": 1,
                                    "individuals": member_count
                                }
                            }
                        )
                        
                        # Add to evacuation history
                        evacuation_history.append({
                            "date": date_registered if date_registered else datetime.now().strftime("%Y-%m-%d"),
                            "center": evac_center_name,
                            "status": "Checked-In"
                        })
                        
                        # Set status to Assigned if center was selected
                        status = "Assigned"

            # Build complete family data object
            family_data = {
                "family_id": family_id,
                "family_code": family_id,  # Alias for compatibility
                "family_name": family_name,
                "head_of_family": head_of_family,
                "head": head_of_family,  # Alias for compatibility
                "head_age": head_age,
                "head_gender": head_gender,
                "address": address,
                "barangay": barangay,
                "purok": "",
                "evac_center": evac_center_name,
                "date_registered": date_registered if date_registered else datetime.now().strftime("%Y-%m-%d"),
                "status": status,
                "contact": contact,
                "contact_number": contact,  # Alias for compatibility
                "members": members,
                "evacuation_history": evacuation_history,
                "relief_history": [],
                "incident_reports": [],
                "created_at": datetime.now(),
                "updated_at": datetime.now(),
                "created_by": session.get("user_id", "unknown")
            }
            
            # Add center assignment fields if center was selected
            if evac_center_id:
                family_data["evac_center_id"] = safe_objectid(evac_center_id)
                family_data["assigned_center_id"] = str(evac_center_id)
                family_data["assigned_center_name"] = evac_center_name
                family_data["assigned_date"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                family_data["date_admitted"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # Insert into database
            result = families_col.insert_one(family_data)

            if result.inserted_id:
                if evac_center_id:
                    flash(f"✅ Family added and assigned to {evac_center_name} successfully!", "success")
                else:
                    flash("✅ Family added successfully!", "success")
                return redirect(url_for("families"))
            else:
                flash("❌ Error adding family to database!", "error")

        except Exception as e:
            flash(f"❌ Error: {str(e)}", "error")
            return redirect(url_for("add_family"))

    # GET request - show form
    evacuation_centers = list(evac_centers_col.find())
    return render_template(
        "add_family.html",
        evacuation_centers=evacuation_centers,
        now=datetime.now()  # ✅ fixed here (called the function)
    )


@app.route("/families/edit/<id>", methods=["GET", "POST"])
@login_required
@role_required("admin", "barangay")
def edit_family(id):
    """Edit existing family information"""
    try:
        family = families_col.find_one({"_id": ObjectId(id)})
        
        if not family:
            flash("❌ Family not found!", "error")
            return redirect(url_for("families"))

        if request.method == "POST":
            # Get updated family info from form
            family_name = request.form.get("family_name", "").strip()
            head_of_family = request.form.get("head_of_family", "").strip()
            head_age = request.form.get("head_age", "")
            head_gender = request.form.get("head_gender", "")
            address = request.form.get("address", "").strip()
            barangay = request.form.get("barangay", "").strip()
            evac_center_id = request.form.get("evac_center", "")
            date_registered = request.form.get("date_registered", "")
            contact = request.form.get("contact", "")
            status = request.form.get("status", "active")

            # Validate required fields
            if not family_name or not head_of_family or not address:
                flash("❌ Please fill in all required fields!", "error")
                return redirect(url_for("edit_family", id=id))

            # Get updated member data
            member_names = request.form.getlist("member_name[]")
            member_relationships = request.form.getlist("relationship[]")
            member_ages = request.form.getlist("member_age[]")
            member_genders = request.form.getlist("member_gender[]")
            member_vulnerables = request.form.getlist("vulnerable[]")

            # Rebuild members list
            members = []
            for i in range(len(member_names)):
                name = member_names[i].strip()
                if name:
                    age = member_ages[i] if i < len(member_ages) else ""
                    vulnerable = member_vulnerables[i] if i < len(member_vulnerables) else "None"
                    
                    is_child = "No"
                    try:
                        if age and int(age) < 12:
                            is_child = "Yes"
                    except ValueError:
                        pass

                    members.append({
                        "name": name,
                        "relationship": member_relationships[i] if i < len(member_relationships) else "",
                        "age": age,
                        "gender": member_genders[i] if i < len(member_genders) else "",
                        "child": is_child,
                        "vulnerable": vulnerable
                    })

            # Handle evacuation center changes
            old_center_id = family.get("evac_center_id") or family.get("assigned_center_id")
            old_center_name = family.get("evac_center", "")
            evac_center_name = ""
            evacuation_history = family.get("evacuation_history", [])
            
            # Calculate member counts
            old_member_count = len(family.get("members", [])) + 1
            new_member_count = len(members) + 1
            
            if evac_center_id:
                center = evac_centers_col.find_one({"_id": safe_objectid(evac_center_id)})
                if center:
                    evac_center_name = center.get("name", "")
                    
                    # If center changed
                    if str(evac_center_id) != str(old_center_id):
                        # Remove from old center
                        if old_center_id:
                            evac_centers_col.update_one(
                                {"_id": safe_objectid(old_center_id)},
                                {
                                    "$inc": {
                                        "current_occupancy": -old_member_count,
                                        "families": -1,
                                        "individuals": -old_member_count
                                    }
                                }
                            )
                        
                        # Add to new center
                        evac_centers_col.update_one(
                            {"_id": safe_objectid(evac_center_id)},
                            {
                                "$inc": {
                                    "current_occupancy": new_member_count,
                                    "families": 1,
                                    "individuals": new_member_count
                                }
                            }
                        )
                        
                        # Update history
                        evacuation_history.append({
                            "date": datetime.now().strftime("%Y-%m-%d"),
                            "center": evac_center_name,
                            "status": "Transferred" if old_center_name else "Checked-In"
                        })
                        
                        status = "Assigned"
                    else:
                        # Same center, but member count changed
                        member_diff = new_member_count - old_member_count
                        if member_diff != 0:
                            evac_centers_col.update_one(
                                {"_id": safe_objectid(evac_center_id)},
                                {
                                    "$inc": {
                                        "current_occupancy": member_diff,
                                        "individuals": member_diff
                                    }
                                }
                            )
            else:
                # Center removed
                if old_center_id:
                    evac_centers_col.update_one(
                        {"_id": safe_objectid(old_center_id)},
                        {
                            "$inc": {
                                "current_occupancy": -old_member_count,
                                "families": -1,
                                "individuals": -old_member_count
                            }
                        }
                    )

            # Prepare updated data
            updated_family = {
                "family_name": family_name,
                "head_of_family": head_of_family,
                "head": head_of_family,
                "head_age": head_age,
                "head_gender": head_gender,
                "address": address,
                "barangay": barangay,
                "evac_center": evac_center_name,
                "date_registered": date_registered,
                "contact": contact,
                "contact_number": contact,
                "status": status,
                "members": members,
                "evacuation_history": evacuation_history,
                "updated_at": datetime.now()
            }
            
            # Update center assignment fields
            if evac_center_id:
                updated_family["evac_center_id"] = safe_objectid(evac_center_id)
                updated_family["assigned_center_id"] = str(evac_center_id)
                updated_family["assigned_center_name"] = evac_center_name
                if str(evac_center_id) != str(old_center_id):
                    updated_family["assigned_date"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    updated_family["date_admitted"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            else:
                # Remove assignment fields
                updated_family["$unset"] = {
                    "evac_center_id": "",
                    "assigned_center_id": "",
                    "assigned_center_name": "",
                    "assigned_date": "",
                    "date_admitted": ""
                }

            # Preserve existing data
            for field in ["family_id", "family_code", "purok", "relief_history", "incident_reports", "created_at", "created_by"]:
                if field in family:
                    updated_family[field] = family[field]

            # Update in database
            if "$unset" in updated_family:
                unset_fields = updated_family.pop("$unset")
                result = families_col.update_one(
                    {"_id": ObjectId(id)},
                    {
                        "$set": updated_family,
                        "$unset": unset_fields
                    }
                )
            else:
                result = families_col.update_one(
                    {"_id": ObjectId(id)}, 
                    {"$set": updated_family}
                )

            if result.modified_count > 0:
                flash("✅ Family information updated successfully!", "success")
            elif result.matched_count > 0:
                flash("⚠️ No changes were made.", "info")
            else:
                flash("❌ Error updating family!", "error")
                
            return redirect(url_for("families"))

        # GET request
        evacuation_centers = list(evac_centers_col.find())
        
        # Get current center ID for pre-selection
        current_center_id = family.get("evac_center_id") or family.get("assigned_center_id")
        if current_center_id:
            family["current_center_id"] = str(current_center_id)
        
        return render_template("edit_family.html", family=family, evacuation_centers=evacuation_centers)

    except Exception as e:
        flash(f"❌ Error: {str(e)}", "error")
        return redirect(url_for("families"))


@app.route("/families/delete/<id>")
@login_required
@role_required("admin")
def delete_family(id):
    """Delete a family (Admin only)"""
    try:
        family = families_col.find_one({"_id": ObjectId(id)})
        
        if family:
            # Remove from evacuation center if assigned
            center_id = family.get("evac_center_id") or family.get("assigned_center_id")
            if center_id:
                member_count = len(family.get("members", [])) + 1
                evac_centers_col.update_one(
                    {"_id": safe_objectid(center_id)},
                    {
                        "$inc": {
                            "current_occupancy": -member_count,
                            "families": -1,
                            "individuals": -member_count
                        }
                    }
                )
            
            # Delete family
            result = families_col.delete_one({"_id": ObjectId(id)})
            if result.deleted_count > 0:
                flash("✅ Family deleted successfully!", "success")
            else:
                flash("❌ Family not found!", "error")
        else:
            flash("❌ Family not found!", "error")
            
    except Exception as e:
        flash(f"❌ Error deleting family: {str(e)}", "error")

    return redirect(url_for("families"))


# Keep all other routes (bulk_delete, export, stats, add_relief, add_incident) unchanged

@app.route("/families/bulk-delete", methods=["POST"])
@login_required
@role_required("admin")
def bulk_delete_families():
    """Delete multiple families at once"""
    try:
        family_ids = request.form.getlist("family_ids[]")
        if not family_ids:
            flash("⚠️ No families selected!", "warning")
            return redirect(url_for("families"))

        object_ids = [ObjectId(fid) for fid in family_ids]
        result = families_col.delete_many({"_id": {"$in": object_ids}})
        flash(f"✅ {result.deleted_count} families deleted successfully!", "success")

    except Exception as e:
        flash(f"❌ Error: {str(e)}", "error")

    return redirect(url_for("families"))


@app.route("/families/export")
@login_required
def export_families():
    """Export families to CSV"""
    try:
        families = list(families_col.find())
        si = StringIO()
        writer = csv.writer(si)

        # CSV Header
        writer.writerow([
            "Family ID", "Family Name", "Head of Family", "Head Age", "Head Gender",
            "Address", "Contact", "Evacuation Center", "Members Count", 
            "Children Count", "Vulnerable Count", "Status", "Date Registered"
        ])

        # Write each family row
        for family in families:
            members = family.get("members", [])
            member_count = len(members) + 1  # +1 for head
            
            # Count children (age < 12)
            children_count = sum(1 for m in members if m.get('child', 'No') == 'Yes')
            
            # Count vulnerable (not 'None')
            vulnerable_count = sum(1 for m in members if m.get('vulnerable', 'None') != 'None')
            
            writer.writerow([
                family.get("family_id", "N/A"),
                family.get("family_name", "N/A"),
                family.get("head_of_family", "N/A"),
                family.get("head_age", "N/A"),
                family.get("head_gender", "N/A"),
                family.get("address", "N/A"),
                family.get("contact", "N/A"),
                family.get("evac_center", "N/A"),
                member_count,
                children_count,
                vulnerable_count,
                family.get("status", "N/A"),
                family.get("date_registered", "N/A")
            ])

        output = make_response(si.getvalue())
        output.headers["Content-Disposition"] = "attachment; filename=families_export.csv"
        output.headers["Content-type"] = "text/csv"
        return output

    except Exception as e:
        flash(f"❌ Error exporting: {str(e)}", "error")
        return redirect(url_for("families"))


@app.route("/api/families/stats")
@login_required
def family_statistics():
    """API endpoint for family statistics"""
    try:
        families = list(families_col.find())
        
        total_members = 0
        total_children = 0
        total_vulnerable = 0
        
        for family in families:
            members = family.get("members", [])
            total_members += len(members) + 1  # +1 for head
            
            for member in members:
                # Count children (under 12)
                age = member.get('age', 0)
                try:
                    if int(age) < 12:
                        total_children += 1
                except (ValueError, TypeError):
                    pass
                
                # Count vulnerable
                if member.get('vulnerable', 'None') != 'None':
                    total_vulnerable += 1
        
        stats = {
            "total_families": len(families),
            "total_members": total_members,
            "total_children": total_children,
            "total_vulnerable": total_vulnerable,
            "by_status": {
                "active": len([f for f in families if f.get("status") == "active"]),
                "transferred": len([f for f in families if f.get("status") == "transferred"]),
                "returned": len([f for f in families if f.get("status") == "returned"])
            },
            "by_center": {}
        }

        # Count families by evacuation center
        for family in families:
            center = family.get("evac_center", "Unassigned")
            stats["by_center"][center] = stats["by_center"].get(center, 0) + 1

        return jsonify(stats)

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/families/<id>/add-relief", methods=["POST"])
@login_required
@role_required("admin", "barangay")
def add_family_relief(id):
    """Add relief history to a family"""
    try:
        relief_date = request.form.get("relief_date", datetime.now().strftime("%Y-%m-%d"))
        relief_type = request.form.get("relief_type", "")
        quantity = request.form.get("quantity", "1")
        remarks = request.form.get("remarks", "")

        if not relief_type:
            flash("❌ Please specify relief type!", "error")
            return redirect(url_for("view_family", id=id))

        relief_entry = {
            "date": relief_date,
            "type": relief_type,
            "quantity": quantity,
            "remarks": remarks
        }

        result = families_col.update_one(
            {"_id": ObjectId(id)},
            {"$push": {"relief_history": relief_entry}}
        )

        if result.modified_count > 0:
            flash("✅ Relief record added successfully!", "success")
        else:
            flash("❌ Failed to add relief record!", "error")

    except Exception as e:
        flash(f"❌ Error: {str(e)}", "error")

    return redirect(url_for("view_family", id=id))


@app.route("/families/<id>/add-incident", methods=["POST"])
@login_required
@role_required("admin", "barangay")
def add_family_incident(id):
    """Add incident report to a family"""
    try:
        incident_date = request.form.get("incident_date", datetime.now().strftime("%Y-%m-%d"))
        report = request.form.get("report", "")
        incident_status = request.form.get("incident_status", "Ongoing")

        if not report:
            flash("❌ Please provide incident details!", "error")
            return redirect(url_for("view_family", id=id))

        incident_entry = {
            "date": incident_date,
            "report": report,
            "status": incident_status
        }

        result = families_col.update_one(
            {"_id": ObjectId(id)},
            {"$push": {"incident_reports": incident_entry}}
        )

        if result.modified_count > 0:
            flash("✅ Incident report added successfully!", "success")
        else:
            flash("❌ Failed to add incident report!", "error")

    except Exception as e:
        flash(f"❌ Error: {str(e)}", "error")

    return redirect(url_for("view_family", id=id))

# ================================================================================================================================================================================================
# ================================================================================================================================================================================================
# ------------------------
# Resources Management
# ------------------------

@app.route("/resources")
@login_required
def resources():
    """Main resources page with inventory, donations, and distributions"""
    resource_list = list(resources_col.find().sort("type", 1))
    donations_list = list(donations_col.find().sort("date", -1).limit(50))
    distributions_list = list(distributions_col.find().sort("date", -1).limit(50))
    
    return render_template(
        "resources.html",
        resources=resource_list,
        donations=donations_list,
        distributions=distributions_list,
        today=datetime.now().strftime('%Y-%m-%d')
    )


@app.route("/resources/add", methods=["GET", "POST"])
@login_required
def add_resource():
    """Add new resource to inventory"""
    if request.method == "POST":
        resource_data = {
            "type": request.form.get("type"),
            "unit": request.form.get("unit"),
            "quantity": int(request.form.get("quantity", 0)),
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "created_by": current_user.username
        }
        resources_col.insert_one(resource_data)
        flash(f"Resource '{resource_data['type']}' added successfully!", "success")
        return redirect(url_for("resources"))
    
    return render_template("add_resource.html")


@app.route("/resources/edit/<id>", methods=["GET", "POST"])
@login_required
def edit_resource(id):
    """Edit existing resource"""
    resource = resources_col.find_one({"_id": ObjectId(id)})
    
    if not resource:
        flash("Resource not found!", "danger")
        return redirect(url_for("resources"))
    
    if request.method == "POST":
        old_quantity = resource.get("quantity", 0)
        new_quantity = int(request.form.get("quantity", 0))
        
        updated_data = {
            "type": request.form.get("type"),
            "unit": request.form.get("unit"),
            "quantity": new_quantity,
            "updated_at": datetime.now(),
            "updated_by": current_user.username
        }
        
        if old_quantity != new_quantity:
            updated_data["last_quantity_change"] = {
                "from": old_quantity,
                "to": new_quantity,
                "date": datetime.now(),
                "by": current_user.username
            }
        
        resources_col.update_one({"_id": ObjectId(id)}, {"$set": updated_data})
        flash(f"Resource '{updated_data['type']}' updated successfully!", "success")
        return redirect(url_for("resources"))
    
    return render_template("edit_resource.html", resource=resource)


@app.route("/resources/delete/<id>")
@login_required
def delete_resource(id):
    """Delete resource from inventory"""
    resource = resources_col.find_one({"_id": ObjectId(id)})
    
    if resource:
        resources_col.delete_one({"_id": ObjectId(id)})
        flash(f"Resource '{resource['type']}' deleted successfully!", "info")
    else:
        flash("Resource not found!", "danger")
    
    return redirect(url_for("resources"))


# ------------------------
# Donation Management
# ------------------------

@app.route("/donations/add", methods=["POST"])
@login_required
def add_donation():
    """Add new donation record"""
    try:
        donation_data = {
            "donor": request.form.get("donor"),
            "item": request.form.get("item"),
            "quantity": int(request.form.get("quantity", 0)),
            "unit": request.form.get("unit"),
            "date": request.form.get("date") or datetime.now().strftime('%Y-%m-%d'),
            "status": "received",
            "created_at": datetime.now(),
            "created_by": current_user.username
        }

        donations_col.insert_one(donation_data)
        flash(f"Donation from '{donation_data['donor']}' recorded successfully!", "success")

    except Exception as e:
        flash(f"Error adding donation: {str(e)}", "danger")

    return redirect(url_for("resources"))


# ------------------------
# Distribution Management
# ------------------------

@app.route("/distributions")
@login_required
def distributions():
    """Display all distributions and history"""
    try:
        distributions_list = list(distributions_col.find().sort("date", -1))
        history_list = list(distributions_col.find({"status": "received"}).sort("date", -1))

        total_distributions = distributions_col.count_documents({})
        completed_distributions = distributions_col.count_documents({"status": "received"})
        pending_distributions = distributions_col.count_documents({"status": "pending"})
        distributions_today = distributions_col.count_documents({
            "date": {"$gte": datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)}
        })

        return render_template(
            "distributions.html",
            distributions=distributions_list,
            history=history_list,
            total_distributions=total_distributions,
            completed_distributions=completed_distributions,
            pending_distributions=pending_distributions,
            distributions_today=distributions_today
        )

    except Exception as e:
        flash(f"Error loading distributions: {str(e)}", "danger")
        return render_template("distributions.html", distributions=[], history=[])


@app.route("/distributions/add", methods=["POST"])
@login_required
def add_distribution():
    """Add new distribution record"""
    try:
        dist_data = {
            "donor": request.form.get("donor"),
            "item": request.form.get("item"),
            "quantity": int(request.form.get("quantity", 0)),
            "unit": request.form.get("unit"),
            "date": request.form.get("date") or datetime.now().strftime('%Y-%m-%d'),
            "status": request.form.get("status", "pending"),
            "received_by": None,
            "created_at": datetime.now(),
            "created_by": current_user.username
        }

        distributions_col.insert_one(dist_data)
        flash(f"Distribution for '{dist_data['item']}' added successfully!", "success")

    except Exception as e:
        flash(f"Error adding distribution: {str(e)}", "danger")

    return redirect(url_for("distributions"))


@app.route("/distribution/<id>")
@login_required
def view_distribution(id):
    """View a single distribution"""
    try:
        dist = distributions_col.find_one({"_id": ObjectId(id)})
        if not dist:
            flash("Distribution not found!", "danger")
            return redirect(url_for("distributions"))

        return render_template("view_distribution.html", dist=dist)

    except Exception as e:
        flash(f"Error viewing distribution: {str(e)}", "danger")
        return redirect(url_for("distributions"))


@app.route("/process_distribution/<id>", methods=["POST"])
@login_required
def process_distribution(id):
    """Mark a distribution as processed/received"""
    try:
        dist = distributions_col.find_one({"_id": ObjectId(id)})
        if not dist:
            return jsonify({"error": "Distribution not found"}), 404

        distributions_col.update_one(
            {"_id": ObjectId(id)},
            {"$set": {
                "status": "received",
                "received_by": current_user.username,
                "received_at": datetime.now()
            }}
        )

        flash(f"Distribution for '{dist.get('item', 'Unknown')}' marked as received!", "success")
        return jsonify({"message": "Distribution processed successfully!"}), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/inventory/export")
@login_required
def export_inventory():
    """Export distributions to CSV"""
    try:
        distributions = list(distributions_col.find())
        si = StringIO()
        writer = csv.writer(si)
        writer.writerow(["Date", "Donor", "Item", "Quantity", "Unit", "Status", "Received By"])

        for dist in distributions:
            date_value = dist.get("date")
            if isinstance(date_value, datetime):
                date_str = date_value.strftime("%Y-%m-%d %H:%M")
            else:
                date_str = str(date_value)

            writer.writerow([
                date_str,
                dist.get("donor", ""),
                dist.get("item", ""),
                dist.get("quantity", 0),
                dist.get("unit", ""),
                dist.get("status", ""),
                dist.get("received_by", "N/A")
            ])

        output = si.getvalue()
        si.close()

        return Response(
            output,
            mimetype="text/csv",
            headers={
                "Content-disposition": f"attachment; filename=inventory_{datetime.now().strftime('%Y%m%d')}.csv"
            }
        )

    except Exception as e:
        flash(f"Error exporting distributions: {str(e)}", "danger")
        return redirect(url_for("distributions"))


# ------------------------
# Evacuation Centers CRUD (admin only)
# ------------------------
# ================================================================
# 🏠 EVACUATION CENTERS CRUD (ADMIN ONLY)
# ================================================================
@app.route("/evac_centers")
@login_required
@role_required("admin")
def evac_centers():
    centers = list(evac_centers_col.find())

    total_centers = len(centers)
    centers_open = sum(1 for c in centers if c.get("status") == "open")
    centers_full = sum(1 for c in centers if c.get("status") == "full")
    centers_closed = sum(1 for c in centers if c.get("status") == "closed")

    return render_template(
        "evac_centers.html",
        centers=centers,
        total_centers=total_centers,
        centers_open=centers_open,
        centers_full=centers_full,
        centers_closed=centers_closed
    )


# ================================================================
# ➕ ADD EVACUATION CENTER
# ================================================================
@app.route("/add_evac_center", methods=["GET", "POST"])
@login_required
@role_required("admin")
def add_evac_center():
    if request.method == "POST":
        facilities = request.form.get("facilities", "")
        facilities_list = [f.strip() for f in facilities.split(",") if f.strip()]

        # Custom string-based ID (avoids ObjectId issues)
        total_centers = evac_centers_col.count_documents({})
        custom_id = f"C{total_centers + 1:03d}"

        center_data = {
            "_id": custom_id,
            "name": request.form.get("name"),
            "address": request.form.get("address"),
            "barangay": request.form.get("barangay", ""),  # Added barangay field
            "status": request.form.get("status", "open"),
            "max_capacity": int(request.form.get("max_capacity", 0)),
            "capacity": int(request.form.get("max_capacity", 0)),  # Alias for compatibility
            "current_occupancy": int(request.form.get("current_occupancy", 0)),
            "manager": request.form.get("manager"),
            "contact": request.form.get("contact"),
            "facilities": facilities_list,
            "families": 0,
            "individuals": 0,
            "center_code": custom_id,  # Added for consistency
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        evac_centers_col.insert_one(center_data)
        flash("Evacuation Center added successfully!", "success")
        return redirect(url_for("evac_centers"))

    return render_template("add_evac_center.html")


# ================================================================
# 👁️ VIEW EVACUATION CENTER
# ================================================================
@app.route("/evac_center/<id>")
@login_required
@role_required("admin")
def view_evac_center(id):
    # Fetch center (safe for string ids like "C001")
    center = evac_centers_col.find_one({"_id": safe_objectid(id)})
    if not center:
        flash("Evacuation Center not found.", "danger")
        return redirect(url_for("evac_centers"))

    # Fetch families assigned to this center - check multiple possible field names
    families = list(families_col.find({
        "$or": [
            {"evac_center_id": safe_objectid(id)},
            {"assigned_center_id": safe_objectid(id)},
            {"assigned_center_id": str(id)}
        ]
    }))

    # Ensure every family dict has member_count
    for fam in families:
        if isinstance(fam.get("members"), list):
            fam["member_count"] = len(fam["members"])
        else:
            fam["member_count"] = fam.get("member_count", fam.get("member_count_estimate", 1))
        
        # Ensure status field exists
        if "status" not in fam:
            fam["status"] = "active"
        
        # Ensure date_admitted exists
        if "date_admitted" not in fam:
            fam["date_admitted"] = fam.get("assigned_date", "N/A")

    # Compute totals server-side
    total_families = len(families)
    total_individuals = sum(f.get("member_count", 1) for f in families)

    # Update center statistics
    evac_centers_col.update_one(
        {"_id": safe_objectid(id)},
        {
            "$set": {
                "families": total_families,
                "individuals": total_individuals
            }
        }
    )

    # Refresh center data
    center = evac_centers_col.find_one({"_id": safe_objectid(id)})

    return render_template(
        "view_evac_center.html",
        center=center,
        families=families,
        total_families=total_families,
        total_individuals=total_individuals
    )


# ================================================================
# ✏️ EDIT EVACUATION CENTER
# ================================================================
@app.route("/edit_evac_center/<id>", methods=["GET", "POST"])
@login_required
@role_required("admin")
def edit_evac_center(id):
    center = evac_centers_col.find_one({"_id": safe_objectid(id)})
    if not center:
        flash("Evacuation Center not found.", "danger")
        return redirect(url_for("evac_centers"))

    if request.method == "POST":
        facilities = request.form.get("facilities", "")
        facilities_list = [f.strip() for f in facilities.split(",") if f.strip()]

        max_cap = int(request.form.get("max_capacity", 0))

        updated_data = {
            "name": request.form.get("name"),
            "address": request.form.get("address"),
            "barangay": request.form.get("barangay", ""),
            "status": request.form.get("status", "open"),
            "max_capacity": max_cap,
            "capacity": max_cap,  # Keep both for compatibility
            "current_occupancy": int(request.form.get("current_occupancy", 0)),
            "manager": request.form.get("manager"),
            "contact": request.form.get("contact"),
            "facilities": facilities_list,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        evac_centers_col.update_one({"_id": safe_objectid(id)}, {"$set": updated_data})
        flash("Evacuation Center updated successfully!", "success")
        return redirect(url_for("evac_centers"))

    return render_template("edit_evac_center.html", center=center)


# ================================================================
# ❌ DELETE EVACUATION CENTER
# ================================================================
@app.route("/delete_evac_center/<id>", methods=["DELETE"])
@login_required
@role_required("admin")
def delete_evac_center(id):
    # Check if there are families assigned
    families_count = families_col.count_documents({
        "$or": [
            {"evac_center_id": safe_objectid(id)},
            {"assigned_center_id": safe_objectid(id)},
            {"assigned_center_id": str(id)}
        ]
    })
    
    if families_count > 0:
        return jsonify({"error": f"Cannot delete. {families_count} families are assigned to this center."}), 400
    
    result = evac_centers_col.delete_one({"_id": safe_objectid(id)})
    if result.deleted_count == 0:
        return jsonify({"error": "Center not found"}), 404
    return jsonify({"message": "Evacuation Center deleted successfully"}), 200


# ================================================================
# 🧍‍♀️ ASSIGN FAMILY TO EVACUATION CENTER
# ================================================================
@app.route("/assign_family/<id>", methods=["GET", "POST"])
@login_required
def assign_family(id):
    """Assign a selected family to an evacuation center"""

    # --- Fetch the family ---
    family = None
    if id == "new":
        # Show all unassigned families
        flash("Please select a family from the Families page first.", "info")
        return redirect(url_for("families"))
    
    if ObjectId.is_valid(id):
        family = families_col.find_one({"_id": ObjectId(id)})
    else:
        family = families_col.find_one({"family_code": id})

    if not family:
        flash("Family record not found.", "danger")
        return redirect(url_for("families"))

    # --- Get all evacuation centers with available capacity ---
    centers = list(evac_centers_col.find())
    
    # Add availability status to each center
    for center in centers:
        current = center.get("current_occupancy", 0)
        capacity = center.get("capacity", center.get("max_capacity", 0))
        center["is_available"] = current < capacity
        center["available_slots"] = capacity - current

    # --- POST handler ---
    if request.method == "POST":
        center_id = request.form.get("center_id")

        if not center_id:
            flash("Please select an evacuation center.", "warning")
            return redirect(url_for("assign_family", id=id))

        # Validate center
        center = evac_centers_col.find_one({"_id": safe_objectid(center_id)})

        if not center:
            flash("Evacuation center not found.", "danger")
            return redirect(url_for("assign_family", id=id))

        # Capacity check
        current_occupancy = center.get("current_occupancy", 0)
        capacity = center.get("capacity", center.get("max_capacity", 0))
        if current_occupancy >= capacity:
            flash("This evacuation center is already full.", "warning")
            return redirect(url_for("assign_family", id=id))

        # Get member count
        member_count = len(family.get("members", [])) if isinstance(family.get("members"), list) else 1

        # Assign the family
        families_col.update_one(
            {"_id": family["_id"]},
            {
                "$set": {
                    "status": "Assigned",
                    "evac_center_id": safe_objectid(center_id),  # Primary field
                    "assigned_center_id": str(center["_id"]),  # Backup field
                    "assigned_center_name": center.get("name", "Unknown"),
                    "assigned_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "date_admitted": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                }
            }
        )

        # Update center occupancy and counts
        evac_centers_col.update_one(
            {"_id": safe_objectid(center_id)},
            {
                "$inc": {
                    "current_occupancy": member_count,
                    "families": 1,
                    "individuals": member_count
                }
            }
        )

        flash(f"Family '{family.get('family_name', 'Unknown')}' assigned to {center.get('name', 'Unnamed Center')}.", "success")
        return redirect(url_for("view_evac_center", id=center_id))

    # --- Render Page ---
    return render_template("assign_family.html", family=family, centers=centers)


# ================================================================
# 🔄 UNASSIGN FAMILY FROM EVACUATION CENTER
# ================================================================
@app.route("/families/<family_id>/unassign/<center_id>")
@login_required
def unassign_family(family_id, center_id):
    """Remove a family from an evacuation center safely."""
    family = families_col.find_one({"_id": safe_objectid(family_id)})
    center = evac_centers_col.find_one({"_id": safe_objectid(center_id)})

    if not family or not center:
        flash("Family or evacuation center not found.", "danger")
        return redirect(url_for("evac_centers"))

    # Get member count
    member_count = len(family.get("members", [])) if isinstance(family.get("members"), list) else 1

    # Unassign family
    families_col.update_one(
        {"_id": safe_objectid(family_id)},
        {
            "$unset": {
                "evac_center_id": "",
                "assigned_center_id": "",
                "assigned_center_name": "",
                "assigned_date": ""
            },
            "$set": {"status": "unassigned"}
        }
    )

    # Reduce occupancy and counts
    evac_centers_col.update_one(
        {"_id": safe_objectid(center_id)},
        {
            "$inc": {
                "current_occupancy": -member_count,
                "families": -1,
                "individuals": -member_count
            }
        }
    )

    flash(f"Family '{family.get('family_name', 'Unknown')}' successfully unassigned from {center['name']}.", "success")
    return redirect(url_for("view_evac_center", id=center_id))

# ------------------------
# Requests CRUD (Barangay-only workflow)
# ------------------------
@app.route("/resource_requests")
@login_required
def resource_requests():
    # Example data structure (replace with actual DB queries)
    all_requests = list(db.resource_requests.find())  # Assuming MongoDB

    # --- Filters ---
    status_filter = request.args.get('status')
    center_filter = request.args.get('center')
    priority_filter = request.args.get('priority')
    search_query = request.args.get('search', '').lower()

    filtered_requests = []
    for req in all_requests:
        # Convert some fields for easy comparison
        req_status = req.get("status", "")
        req_priority = req.get("priority", "")
        req_center = str(req.get("evac_center_id", ""))
        req_name = req.get("requested_by", "").lower()
        
        # Apply filters
        if status_filter and req_status != status_filter:
            continue
        if center_filter and req_center != center_filter:
            continue
        if priority_filter and req_priority != priority_filter:
            continue
        if search_query and search_query not in req_name:
            continue
        filtered_requests.append(req)

    # --- Pagination Setup ---
    page = int(request.args.get("page", 1))
    per_page = 10
    total = len(filtered_requests)
    pages = ceil(total / per_page)
    start = (page - 1) * per_page
    end = start + per_page
    paginated_requests = filtered_requests[start:end]

    # --- Dummy Evacuation Centers ---
    centers = { 
        "1": "San Miguel Evacuation Center", 
        "2": "Sta. Lucia Covered Court",
        "3": "Poblacion Gymnasium"
    }

    # --- Compute Stats (counts per status) ---
    stats = {
        "pending": sum(1 for r in all_requests if r.get("status") == "Pending"),
        "approved": sum(1 for r in all_requests if r.get("status") == "Approved"),
        "in_transit": sum(1 for r in all_requests if r.get("status") == "In Transit"),
        "received": sum(1 for r in all_requests if r.get("status") == "Received"),
    }

    # --- Pagination Helper Object ---
    class Pagination:
        def __init__(self, page, per_page, total):
            self.page = page
            self.per_page = per_page
            self.total = total
            self.pages = ceil(total / per_page)
        @property
        def has_prev(self):
            return self.page > 1
        @property
        def has_next(self):
            return self.page < self.pages
        @property
        def prev_num(self):
            return self.page - 1
        @property
        def next_num(self):
            return self.page + 1
        def iter_pages(self):
            return range(1, self.pages + 1)

    pagination = Pagination(page, per_page, total)

    # --- Render Template ---
    return render_template(
        "resource_requests.html",
        requests=paginated_requests,
        centers=centers,
        pagination=pagination,
        stats=stats
    )

# ------------------------
# Reports (admin + barangay)
# ------------------------
@app.route("/reports")
@login_required
@role_required("admin", "barangay")
def reports():
    total_families = families_col.count_documents({})
    total_resources = list(resources_col.aggregate([{"$group": {"_id": None, "sum": {"$sum": "$quantity"}}}]))
    total_distributions = distributions_col.count_documents({})
    total_centers = evac_centers_col.count_documents({})

    center_data = list(evac_centers_col.find())
    total_capacity = sum(int(c.get("capacity", 0)) for c in center_data) if center_data else 0
    total_occupancy = sum(int(c.get("current_occupancy", 0)) for c in center_data) if center_data else 0

    resource_breakdown = list(resources_col.aggregate([{"$group": {"_id": "$type", "total": {"$sum": "$quantity"}}}]))

    return render_template(
        "reports.html",
        total_families=total_families,
        total_resources=total_resources[0]["sum"] if total_resources else 0,
        total_distributions=total_distributions,
        total_centers=total_centers,
        total_capacity=total_capacity,
        total_occupancy=total_occupancy,
        resource_breakdown=resource_breakdown
    )


@app.route("/reports/export/csv")
@login_required
@role_required("admin", "barangay")
def export_csv():
    import io, csv, datetime
    from flask import Response

    output = io.StringIO()
    writer = csv.writer(output)

    # Header row
    writer.writerow(["Report Type", "Detail", "Count/Value", "Generated At"])

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Families
    writer.writerow(["Families", "Total Families", families_col.count_documents({}), now])

    # Inventory total quantity
    total_quantity = sum([int(r.get("quantity", 0)) for r in resources_col.find()])
    writer.writerow(["Resources", "Total Quantity", total_quantity, now])

    # Inventory by status
    status_counts = {"Adequate": 0, "Low": 0, "Critical": 0}
    for item in resources_col.find():
        qty = int(item.get("quantity", 0))
        reorder = int(item.get("reorder_level", 0))
        if qty >= reorder * 2:
            status_counts["Adequate"] += 1
        elif qty >= reorder:
            status_counts["Low"] += 1
        else:
            status_counts["Critical"] += 1

    for status, count in status_counts.items():
        writer.writerow(["Resources by Status", status, count, now])

    # Inventory by category
    category_counts = {}
    for item in resources_col.find():
        cat = item.get("category", "Other")
        category_counts[cat] = category_counts.get(cat, 0) + int(item.get("quantity", 0))

    for cat, count in category_counts.items():
        writer.writerow(["Resources by Category", cat, count, now])

    # Distributions total
    writer.writerow(["Distributions", "Total Distributions", distributions_col.count_documents({}), now])

    # Distributions by status
    dist_status_counts = {"Received": 0, "Pending": 0, "Processing": 0}
    for dist in distributions_col.find():
        status = dist.get("status", "Pending").capitalize()
        if status in dist_status_counts:
            dist_status_counts[status] += 1

    for status, count in dist_status_counts.items():
        writer.writerow(["Distributions by Status", status, count, now])

    # Distributions by category
    dist_category_counts = {}
    for dist in distributions_col.find():
        cat = dist.get("category", "Other")
        qty = int(dist.get("quantity", 0))
        dist_category_counts[cat] = dist_category_counts.get(cat, 0) + qty

    for cat, count in dist_category_counts.items():
        writer.writerow(["Distributions by Category", cat, count, now])

    # Evacuation centers
    writer.writerow(["Evacuation Centers", "Total Centers", evac_centers_col.count_documents({}), now])

    # Prepare response
    response = Response(output.getvalue(), mimetype="text/csv")
    response.headers["Content-Disposition"] = "attachment; filename=report.csv"
    return response



# ------------------------
# Manage Users (admin only)
# ------------------------
@app.route("/manage_users")
@login_required
@role_required("admin")
def manage_users():
    # Fetch all users
    users = list(users_col.find({}, {
        "_id": 1,
        "name": 1,
        "email": 1,
        "role": 1,
        "is_active": 1,
        "last_login": 1
    }))

    # Separate admins for Admins tab
    admins = [user for user in users if user.get("role") == "admin"]

    # Count users by role
    roles_dict = {}
    for user in users:
        role = user.get("role", "Unknown")
        roles_dict[role] = roles_dict.get(role, 0) + 1

    roles = [{"name": role, "count": count} for role, count in roles_dict.items()]

    # Stats cards
    total_users = len(users)
    active_users = sum(1 for u in users if u.get("is_active"))
    inactive_users = total_users - active_users
    admin_count = len(admins)

    return render_template(
        "manage_users.html",
        users=users,
        admins=admins,
        roles=roles,
        total_users=total_users,
        active_users=active_users,
        inactive_users=inactive_users,
        admin_count=admin_count
    )

# ------------------------
# Add User (admin only)
# ------------------------
@app.route("/add_user", methods=["POST"])
@login_required
@role_required("admin")
def add_user():
    name = request.form.get("name")
    email = request.form.get("email")
    password = request.form.get("password")  # Make sure to hash it!
    role = request.form.get("role")
    is_active = bool(int(request.form.get("is_active", 1)))

    users_col.insert_one({
        "name": name,
        "email": email,
        "password": generate_password_hash(password),
        "role": role,
        "is_active": is_active,
        "last_login": None
    })

    return redirect(url_for("manage_users"))

# ------------------------
# Main Run
# ------------------------
if __name__ == "__main__":
    app.run(debug=True)
