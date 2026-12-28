(() => {
    const API_BASE_URL = "http://localhost:8012";
    let refreshPromise = null;

    function clearStaffSession() {
        sessionStorage.removeItem("sinday-staff-token");
        sessionStorage.removeItem("sinday-staff-user");
        window.location.href = "login.html";
    }

    function refreshStaffAccessToken() {
        if (!refreshPromise) {
            refreshPromise = (async () => {
                const response = await fetch(
                    `${API_BASE_URL}/api/auth/staff/refresh`,
                    {
                        method: "POST",
                        credentials: "include",
                        headers: { "Accept": "application/json" }
                    }
                );
                const result = await response.json().catch(() => ({}));

                if (!response.ok || !result.access_token) {
                    if (response.status === 401) clearStaffSession();
                    throw new Error(
                        result.detail || "Staff session expired. Please log in again."
                    );
                }

                sessionStorage.setItem("sinday-staff-token", result.access_token);
                return result.access_token;
            })().finally(() => {
                refreshPromise = null;
            });
        }

        return refreshPromise;
    }

    window.sindayStaffApiFetch = async (path, options = {}) => {
        let accessToken = sessionStorage.getItem("sinday-staff-token");
        if (!accessToken) accessToken = await refreshStaffAccessToken();

        const send = token => fetch(`${API_BASE_URL}${path}`, {
            ...options,
            credentials: "omit",
            cache: "no-store",
            headers: {
                ...(options.headers || {}),
                "Authorization": `Bearer ${token}`,
                "Accept": options.headers?.Accept || "application/json"
            }
        });

        let response = await send(accessToken);
        if (response.status !== 401) return response;

        const latestToken = sessionStorage.getItem("sinday-staff-token");
        if (latestToken && latestToken !== accessToken) {
            response = await send(latestToken);
            if (response.status !== 401) return response;
        }

        accessToken = await refreshStaffAccessToken();
        response = await send(accessToken);
        if (response.status === 401) clearStaffSession();
        return response;
    };
})();
