
document.addEventListener("DOMContentLoaded", function () {
    const API_BASE_URL = "http://localhost:8012";
    const loginForm = document.getElementById("loginForm");

    const navigation = document.querySelector(".sidebar-nav");
    if (navigation && !navigation.querySelector("[data-auth-logout]")) {
        const logoutLink = document.createElement("a");
        logoutLink.href = "#logout";
        logoutLink.className = "nav-item";
        logoutLink.dataset.authLogout = "admin";
        logoutLink.innerHTML = '<i class="fa-solid fa-right-from-bracket" aria-hidden="true"></i><span>Log out</span>';
        logoutLink.addEventListener("click", async event => {
            event.preventDefault();
            logoutLink.setAttribute("aria-disabled", "true");
            try {
                const response = await fetch(`${API_BASE_URL}/api/auth/admin/logout`, {
                    method: "POST",
                    credentials: "include",
                    headers: { "Accept": "application/json" }
                });
                const result = await response.json();
                if (!response.ok || !result.success) {
                    throw new Error(result.detail || "Unable to log out.");
                }
                sessionStorage.removeItem("sinday-admin-token");
                sessionStorage.removeItem("sinday-admin-user");
                window.location.href = "login.html";
            } catch (error) {
                logoutLink.removeAttribute("aria-disabled");
                alert(error.message || "Unable to log out. Please try again.");
            }
        });
        navigation.appendChild(logoutLink);
    }

    if (loginForm) {
        loginForm.addEventListener("submit", async function (event) {
            event.preventDefault();

            const formMessage = document.getElementById("formMessage");
            const submitButton = loginForm.querySelector('button[type="submit"]');

            if (formMessage) formMessage.textContent = "";
            if (submitButton) submitButton.disabled = true;

            try {
                const formData = new FormData(loginForm);

                const response = await fetch(`${API_BASE_URL}/api/auth/token`, {
                    method: "POST",
                    credentials: "include",
                    headers: {
                        "Content-Type": "application/x-www-form-urlencoded"
                    },
                    body: new URLSearchParams({
                        username: formData.get("email").trim(),
                        password: formData.get("password")
                    })
                });

                const result = await response.json();

                if (!response.ok) {
                    throw new Error(result.detail || "Login failed.");
                }

                const tokenResponse = await fetch(`${API_BASE_URL}/api/admin/me`, {
                    credentials: "omit",
                    headers: {
                        "Authorization": `Bearer ${result.access_token}`
                    }
                });

                const user = await tokenResponse.json();

                if (!tokenResponse.ok || user.role !== "admin") {
                    throw new Error("This account does not have Admin access.");
                }

                sessionStorage.setItem("sinday-admin-token", result.access_token);
                sessionStorage.setItem("sinday-admin-user", JSON.stringify(user));

                window.location.href = "dashboard.html";

            } catch (error) {
                if (formMessage) {
                    formMessage.textContent = error.message;
                } else {
                    alert(error.message);
                }
            } finally {
                if (submitButton) submitButton.disabled = false;
            }
        });
    }
});
