(() => {
    const nativeFetch = window.fetch.bind(window);
    let csrf = "";
    let signedIn = false;
    const ready = nativeFetch("/api/auth/session", { credentials: "same-origin", cache: "no-store" })
        .then(r => r.json()).then(data => {
            signedIn = data.authenticated;
            csrf = data.csrf_token || "";
            updateButtons();
        }).catch(() => {});

    window.fetch = async (input, options = {}) => {
        const url = new URL(input instanceof Request ? input.url : input, location.href);
        const method = (options.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
        if (url.origin === location.origin && url.pathname.startsWith("/api/") &&
            !url.pathname.startsWith("/api/auth/") && !["GET", "HEAD", "OPTIONS"].includes(method)) {
            await ready;
            const headers = new Headers(options.headers || (input instanceof Request ? input.headers : undefined));
            if (csrf) headers.set("X-CSRF-Token", csrf);
            options = { ...options, headers, credentials: "same-origin" };
        }
        const result = await nativeFetch(input, options);
        if (url.origin === location.origin && url.pathname.startsWith("/api/") && result.status === 401) {
            signedIn = false;
            csrf = "";
            updateButtons();
        }
        return result;
    };

    function updateButtons() {
        document.querySelectorAll(".evaluator-access").forEach(button => {
            const label = signedIn ? "Evaluator session" : "Evaluator sign in";
            if (button.textContent !== label) button.textContent = label;
        });
    }

    function mount() {
        if (!document.getElementById("evaluator-dialog")) {
            const dialog = document.createElement("dialog");
            dialog.id = "evaluator-dialog";
            dialog.setAttribute("aria-labelledby", "evaluator-title");
            dialog.innerHTML = `<form id="evaluator-form">
                <h2 id="evaluator-title">Evaluator access</h2>
                <p>Sign in to use protected research operations.</p>
                <label for="evaluator-password">Evaluator password</label>
                <input id="evaluator-password" type="password" autocomplete="current-password" required>
                <p id="evaluator-message" role="status" aria-live="polite"></p>
                <div class="evaluator-actions"><button type="submit">Sign in</button>
                <button type="button" id="evaluator-logout">Sign out</button>
                <button type="button" id="evaluator-close">Close</button></div></form>`;
            document.body.append(dialog);
            const form = dialog.querySelector("form");
            const password = dialog.querySelector("#evaluator-password");
            const message = dialog.querySelector("#evaluator-message");
            dialog.querySelector("#evaluator-close").onclick = () => dialog.close();
            dialog.querySelector("#evaluator-logout").onclick = async () => {
                try {
                    const result = await nativeFetch("/api/auth/logout", {method:"POST", credentials:"same-origin", headers:{"X-CSRF-Token":csrf}});
                    if (!result.ok) throw new Error("Could not sign out; the session may have expired.");
                    csrf = ""; signedIn = false; updateButtons(); dialog.close(); location.reload();
                } catch (error) { message.textContent = error.message; }
            };
            form.onsubmit = async event => {
                event.preventDefault();
                message.textContent = "Signing in…";
                try {
                    const result = await nativeFetch("/api/auth/login", {method:"POST", credentials:"same-origin", headers:{"Content-Type":"application/json"}, body:JSON.stringify({password:password.value})});
                    password.value = "";
                    const data = await result.json();
                    if (!result.ok) throw new Error(data.detail || "Sign in failed.");
                    csrf = data.csrf_token; signedIn = true; updateButtons(); dialog.close(); location.reload();
                } catch (error) { message.textContent = error.message; }
            };
        }
        for (const parent of [document.querySelector("header"), document.querySelector(".readable-intro")]) {
            if (!parent || parent.querySelector(".evaluator-access")) continue;
            const button = document.createElement("button");
            button.type = "button";
            button.className = "evaluator-access";
            button.onclick = () => {
                const dialog = document.getElementById("evaluator-dialog");
                dialog.querySelector("#evaluator-message").textContent = signedIn ? "You are signed in." : "";
                dialog.showModal();
            };
            parent.append(button);
        }
        updateButtons();
    }
    document.addEventListener("DOMContentLoaded", () => {
        mount();
        new MutationObserver(mount).observe(document.getElementById("main"), {childList:true, subtree:true});
    });
})();
