
document.addEventListener("DOMContentLoaded", async () => {
    const notificationLink = document.querySelector(
        '.nav-item[href="notification.html"]'
    );

    if (!notificationLink) return;
    if (typeof window.sindayStaffApiFetch !== "function") return;

    try {
        const response = await window.sindayStaffApiFetch(
            "/api/staff/inventory",
            { method: "GET" }
        );

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load notifications.");
        }

        const lowStockCount = (data.products || []).filter(product => {
            const stock = Number(product.stock_quantity) || 0;

            return stock <= 50;
        }).length;

        let badge = notificationLink.querySelector(".notification-badge");

        if (badge) badge.remove();

        if (lowStockCount > 0) {
            badge = document.createElement("span");
            badge.className = "notification-badge";
            badge.textContent = lowStockCount > 99 ? "99+" : lowStockCount;
            badge.setAttribute("aria-label", `${lowStockCount} low-stock products`);

            notificationLink.appendChild(badge);
        }

    } catch (error) {
        console.error("Notification badge error:", error);
    }
});
