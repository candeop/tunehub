const sessionDeviceIcons = new Map([
    ["Computer", "monitor"],
    ["Mobile", "smartphone"],
    ["Tablet", "tablet"],
]);

async function loadActiveSessions(panel) {
    const status = panel.querySelector("[data-session-status]");
    const table = panel.querySelector("[data-session-table]");
    const rows = table.querySelector("tbody");
    const formatDate = (value) => value ? new Date(value).toLocaleString() : "—";

    rows.replaceChildren();
    table.hidden = true;
    status.textContent = "Loading sessions…";
    status.hidden = false;

    try {
        const response = await fetch(panel.dataset.listUrl, {
            headers: { Accept: "application/json" },
        });

        if (!response.ok || response.redirected) {
            throw new Error("Unable to load sessions");
        }

        const { sessions, csrf_token: csrfToken } = await response.json();

        if (sessions.length === 0) {
            status.textContent = "No active sessions found.";
            return;
        }

        for (const session of sessions) {
            const row = rows.insertRow();
            const deviceCell = row.insertCell();
            const deviceLabel = document.createElement("span");
            deviceLabel.className = "session-device";

            const deviceType = (session.device || "").split(" - ")[0];
            const iconName = sessionDeviceIcons.get(deviceType) || "help-circle";
            const icon = window.feather?.icons[iconName];

            if (icon) {
                deviceLabel.insertAdjacentHTML("beforeend", icon.toSvg({
                    class: "session-device-icon",
                    "aria-hidden": "true",
                }));
            }

            deviceLabel.append(session.device || "Unknown device");
            deviceCell.append(deviceLabel);
            const values = [
                session.browser,
                session.ip_address,
                formatDate(session.created_at),
                formatDate(session.last_activity),
                formatDate(session.expires_at),
            ];

            for (const value of values) {
                row.insertCell().textContent = value || "—";
            }

            const actions = row.insertCell();

            if (session.is_current) {
                const badge = document.createElement("span");
                badge.className = "badge session-current-badge";
                badge.textContent = "Current session";
                deviceCell.append(badge);
            } else {
                const button = document.createElement("button");
                button.type = "button";
                button.className = "btn btn-sm btn-outline-danger";
                button.textContent = "Revoke";
                button.addEventListener("click", () => revokeSession(panel, session.id, csrfToken));
                actions.append(button);
            }
        }

        table.hidden = false;
        status.hidden = true;
    } catch (error) {
        status.textContent = "Unable to load active sessions. Please reload the page.";
    }
}

async function revokeSession(panel, sessionId, csrfToken) {
    const status = panel.querySelector("[data-session-status]");
    const buttons = panel.querySelectorAll("tbody button");
    const revokeUrl = panel.dataset.revokeUrl.replace("/0/revoke", `/${sessionId}/revoke`);

    for (const button of buttons) {
        button.disabled = true;
    }

    status.textContent = "Revoking session…";
    status.hidden = false;

    try {
        const response = await fetch(revokeUrl, {
            method: "POST",
            headers: {
                Accept: "application/json",
                "X-CSRFToken": csrfToken,
            },
        });

        if (!response.ok || response.redirected) {
            throw new Error("Unable to revoke session");
        }

        await loadActiveSessions(panel);
    } catch {
        status.textContent = "Unable to revoke the session. Refresh the page and try again.";

        for (const button of buttons) {
            button.disabled = false;
        }
    }
}

const activeSessionsPanel = document.getElementById("active-sessions");

if (activeSessionsPanel) {
    loadActiveSessions(activeSessionsPanel);
}
