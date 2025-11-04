// static/js/dashboard-charts.js
// Dashboard Charts and Interactions

document.addEventListener('DOMContentLoaded', function() {
    initializeCharts();
    setupRefreshFunctionality();
    setupTooltips();
});

// Chart configurations
const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
        legend: {
            position: 'bottom',
            labels: {
                padding: 20,
                font: {
                    size: 12
                }
            }
        },
        tooltip: {
            backgroundColor: 'rgba(0, 0, 0, 0.8)',
            titleColor: 'white',
            bodyColor: 'white',
            cornerRadius: 8,
            padding: 12
        }
    },
    scales: {
        y: {
            beginAtZero: true,
            grid: {
                color: 'rgba(0, 0, 0, 0.1)'
            },
            ticks: {
                font: {
                    size: 11
                }
            }
        },
        x: {
            grid: {
                color: 'rgba(0, 0, 0, 0.1)'
            },
            ticks: {
                font: {
                    size: 11
                },
                maxRotation: 45
            }
        }
    }
};

function initializeCharts() {
    // Evacuees per Center Chart
    const evacueesCtx = document.getElementById('evacueesChart');
    if (evacueesCtx) {
        new Chart(evacueesCtx, {
            type: 'bar',
            data: {
                labels: window.evacuees_labels || [],
                datasets: [{
                    label: 'Number of Evacuees',
                    data: window.evacuees_data || [],
                    backgroundColor: 'rgba(37, 99, 235, 0.7)',
                    borderColor: 'rgba(37, 99, 235, 1)',
                    borderWidth: 2,
                    borderRadius: 6,
                    borderSkipped: false,
                }]
            },
            options: {
                ...chartOptions,
                plugins: {
                    ...chartOptions.plugins,
                    tooltip: {
                        ...chartOptions.plugins.tooltip,
                        callbacks: {
                            label: function(context) {
                                return `${context.parsed.y} evacuees`;
                            }
                        }
                    }
                },
                scales: {
                    ...chartOptions.scales,
                    y: {
                        ...chartOptions.scales.y,
                        title: {
                            display: true,
                            text: 'Number of Evacuees'
                        }
                    }
                }
            }
        });
    }

    // Inventory Pie Chart
    const inventoryCtx = document.getElementById('inventoryChart');
    if (inventoryCtx) {
        new Chart(inventoryCtx, {
            type: 'pie',
            data: {
                labels: ['Remaining Stock', 'Distributed'],
                datasets: [{
                    data: window.inventory_data || [0, 0],
                    backgroundColor: [
                        'rgba(34, 197, 94, 0.8)',
                        'rgba(239, 68, 68, 0.8)'
                    ],
                    borderColor: [
                        'rgba(34, 197, 94, 1)',
                        'rgba(239, 68, 68, 1)'
                    ],
                    borderWidth: 2,
                    hoverOffset: 10
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            padding: 20,
                            font: {
                                size: 12
                            }
                        }
                    },
                    tooltip: {
                        backgroundColor: 'rgba(0, 0, 0, 0.8)',
                        titleColor: 'white',
                        bodyColor: 'white',
                        cornerRadius: 8,
                        padding: 12,
                        callbacks: {
                            label: function(context) {
                                const total = context.dataset.data.reduce((a, b) => a + b, 0);
                                const percentage = ((context.parsed / total) * 100).toFixed(1);
                                return `${context.label}: ${context.parsed} (${percentage}%)`;
                            }
                        }
                    }
                }
            }
        });
    }

    // Vulnerable Groups Doughnut Chart
    const vulnerableCtx = document.getElementById('vulnerableChart');
    if (vulnerableCtx) {
        new Chart(vulnerableCtx, {
            type: 'doughnut',
            data: {
                labels: ['Infants (0-2)', 'Elderly (60+)', 'PWDs', 'Pregnant Women'],
                datasets: [{
                    data: window.vulnerable_data || [0, 0, 0, 0],
                    backgroundColor: [
                        'rgba(255, 206, 86, 0.8)',
                        'rgba(153, 102, 255, 0.8)',
                        'rgba(255, 159, 64, 0.8)',
                        'rgba(54, 162, 235, 0.8)'
                    ],
                    borderColor: [
                        'rgba(255, 206, 86, 1)',
                        'rgba(153, 102, 255, 1)',
                        'rgba(255, 159, 64, 1)',
                        'rgba(54, 162, 235, 1)'
                    ],
                    borderWidth: 2,
                    hoverOffset: 10
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '60%',
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            padding: 15,
                            font: {
                                size: 11
                            }
                        }
                    },
                    tooltip: {
                        backgroundColor: 'rgba(0, 0, 0, 0.8)',
                        titleColor: 'white',
                        bodyColor: 'white',
                        cornerRadius: 8,
                        padding: 12,
                        callbacks: {
                            label: function(context) {
                                const total = context.dataset.data.reduce((a, b) => a + b, 0);
                                const percentage = total > 0 ? ((context.parsed / total) * 100).toFixed(1) : 0;
                                return `${context.label}: ${context.parsed} people (${percentage}%)`;
                            }
                        }
                    }
                }
            }
        });
    }

    // Weekly Relief Distribution Chart
    const weeklyCtx = document.getElementById('weeklyChart');
    if (weeklyCtx) {
        new Chart(weeklyCtx, {
            type: 'line',
            data: {
                labels: window.weekly_labels || ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
                datasets: [{
                    label: 'Relief Packs Distributed',
                    data: window.weekly_data || [0, 0, 0, 0, 0, 0, 0],
                    borderColor: 'rgba(34, 197, 94, 1)',
                    backgroundColor: 'rgba(34, 197, 94, 0.1)',
                    borderWidth: 3,
                    fill: true,
                    tension: 0.4,
                    pointBackgroundColor: 'rgba(34, 197, 94, 1)',
                    pointBorderColor: '#ffffff',
                    pointBorderWidth: 2,
                    pointRadius: 6,
                    pointHoverRadius: 8
                }]
            },
            options: {
                ...chartOptions,
                plugins: {
                    ...chartOptions.plugins,
                    tooltip: {
                        ...chartOptions.plugins.tooltip,
                        callbacks: {
                            label: function(context) {
                                return `${context.parsed.y} relief packs distributed`;
                            }
                        }
                    }
                },
                scales: {
                    ...chartOptions.scales,
                    y: {
                        ...chartOptions.scales.y,
                        title: {
                            display: true,
                            text: 'Relief Packs'
                        }
                    },
                    x: {
                        ...chartOptions.scales.x,
                        title: {
                            display: true,
                            text: 'Days of the Week'
                        }
                    }
                }
            }
        });
    }
}

function setupRefreshFunctionality() {
    const refreshBtn = document.querySelector('.btn-outline-info');
    if (refreshBtn) {
        refreshBtn.addEventListener('click', function() {
            refreshDashboard();
        });
    }

    // Auto refresh every 5 minutes
    setInterval(refreshDashboard, 300000);
}

function refreshDashboard() {
    const refreshBtn = document.querySelector('.btn-outline-info');
    if (refreshBtn) {
        refreshBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Refreshing...';
        refreshBtn.disabled = true;
    }

    fetch('/api/dashboard/refresh')
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                updateDashboardData(data.data);
                showNotification('Dashboard refreshed successfully', 'success');
            } else {
                showNotification('Error refreshing dashboard', 'error');
            }
        })
        .catch(error => {
            console.error('Error refreshing dashboard:', error);
            showNotification('Error refreshing dashboard', 'error');
        })
        .finally(() => {
            if (refreshBtn) {
                refreshBtn.innerHTML = '<i class="fas fa-sync"></i> Refresh Data';
                refreshBtn.disabled = false;
            }
        });
}

function updateDashboardData(data) {
    // Update stats cards
    const statsElements = {
        'total_families': '.stats-card.bg-primary h2',
        'families_in_evac': '.stats-card.bg-success h2',
        'pending_requests': '.stats-card.bg-warning h2',
        'relief_distributed_today': '.stats-card.bg-danger h2',
        'health_alerts': '.stats-card.bg-dark h2'
    };

    Object.keys(statsElements).forEach(key => {
        const element = document.querySelector(statsElements[key]);
        if (element && data[key] !== undefined) {
            animateNumber(element, parseInt(element.textContent) || 0, data[key]);
        }
    });

    // Update evacuation centers badges
    const openBadge = document.querySelector('.badge.bg-success');
    const fullBadge = document.querySelector('.badge.bg-warning');
    const closedBadge = document.querySelector('.badge.bg-secondary');

    if (openBadge) openBadge.textContent = `${data.centers_open || 0} Open`;
    if (fullBadge) fullBadge.textContent = `${data.centers_full || 0} Full`;
    if (closedBadge) closedBadge.textContent = `${data.centers_closed || 0} Closed`;

    // Update alerts
    updateAlertsPanel(data.alerts || []);

    // Re-initialize charts with new data
    window.evacuees_labels = data.evacuees_labels;
    window.evacuees_data = data.evacuees_data;
    window.inventory_data = data.inventory_data;
    window.vulnerable_data = data.vulnerable_data;
    window.weekly_data = data.weekly_data;
    window.weekly_labels = data.weekly_labels;

    // Destroy existing charts and reinitialize
    Chart.helpers.each(Chart.instances, function(instance) {
        instance.destroy();
    });
    initializeCharts();
}

function animateNumber(element, start, end) {
    const duration = 1000;
    const startTime = performance.now();

    function animate(currentTime) {
        const elapsed = currentTime - startTime;
        const progress = Math.min(elapsed / duration, 1);
        const current = Math.floor(start + (end - start) * progress);

        element.textContent = current;

        if (progress < 1) {
            requestAnimationFrame(animate);
        }
    }

    requestAnimationFrame(animate);
}

function updateAlertsPanel(alerts) {
    const alertsContainer = document.querySelector('.alerts-container');
    if (!alertsContainer) return;

    if (alerts.length === 0) {
        alertsContainer.innerHTML = `
            <div class="alert-item alert-success">
                <div class="alert-icon">
                    <i class="fas fa-check-circle"></i>
                </div>
                <div class="alert-content">
                    <strong>All Clear</strong>
                    <p>No active alerts at this time</p>
                </div>
            </div>
        `;
        return;
    }

    const alertsHTML = alerts.map(alert => `
        <div class="alert-item alert-${alert.type}">
            <div class="alert-icon">
                ${getAlertIcon(alert.type)}
            </div>
            <div class="alert-content">
                <strong>${alert.title}</strong>
                <p>${alert.message}</p>
                <small class="alert-time">${alert.timestamp}</small>
            </div>
        </div>
    `).join('');

    alertsContainer.innerHTML = alertsHTML;
}

function getAlertIcon(type) {
    switch (type) {
        case 'critical':
            return '<i class="fas fa-exclamation-circle"></i>';
        case 'warning':
            return '<i class="fas fa-exclamation-triangle"></i>';
        case 'success':
            return '<i class="fas fa-check-circle"></i>';
        default:
            return '<i class="fas fa-info-circle"></i>';
    }
}

function showNotification(message, type) {
    // Create notification element
    const notification = document.createElement('div');
    notification.className = `notification notification-${type}`;
    notification.innerHTML = `
        <div class="notification-content">
            <i class="fas fa-${type === 'success' ? 'check-circle' : 'exclamation-circle'}"></i>
            <span>${message}</span>
        </div>
    `;

    // Add styles
    notification.style.cssText = `
        position: fixed;
        top: 20px;
        right: 20px;
        background: ${type === 'success' ? '#10b981' : '#ef4444'};
        color: white;
        padding: 15px 20px;
        border-radius: 8px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
        z-index: 9999;
        opacity: 0;
        transform: translateX(100%);
        transition: all 0.3s ease;
    `;

    document.body.appendChild(notification);

    // Animate in
    setTimeout(() => {
        notification.style.opacity = '1';
        notification.style.transform = 'translateX(0)';
    }, 100);

    // Remove after 3 seconds
    setTimeout(() => {
        notification.style.opacity = '0';
        notification.style.transform = 'translateX(100%)';
        setTimeout(() => {
            if (notification.parentNode) {
                notification.parentNode.removeChild(notification);
            }
        }, 300);
    }, 3000);
}

function setupTooltips() {
    // Initialize Bootstrap tooltips if available
    if (typeof bootstrap !== 'undefined') {
        const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
        tooltipTriggerList.map(function(tooltipTriggerEl) {
            return new bootstrap.Tooltip(tooltipTriggerEl);
        });
    }
}

// Export functions for external use
window.DashboardCharts = {
    refresh: refreshDashboard,
    updateData: updateDashboardData,
    showNotification: showNotification
};