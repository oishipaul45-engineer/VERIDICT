(() => {
    const main = document.getElementById("main");
    const directory = document.getElementById("directory");
    const skip = document.createElement("a");

    skip.className = "skip-link";
    skip.href = "#main";
    skip.textContent = "Skip to main content";
    skip.addEventListener("click", () => main.focus());
    document.body.prepend(skip);

    directory.setAttribute("aria-label", "Research instruments");

    document.addEventListener("click", event => {
        const button = event.target.closest("button");
        if (button && (button.matches("#directory .tile") ||
            /\b(?:go|home)\s*\(/.test(button.getAttribute("onclick") || ""))) {
            requestAnimationFrame(() => main.focus({ preventScroll: true }));
        }
    });

    let directoryOpener = null;
    document.addEventListener("click", event => {
        const control = event.target.closest("button");
        if (directory.hidden && control &&
            (control.id === "menu" || control.id === "brand" ||
             control.getAttribute("aria-controls") === "directory" ||
             control.textContent.trim() === "Open research instruments")) {
            directoryOpener = control;
            requestAnimationFrame(() => {
                if (!directory.hidden) directory.querySelector("select, button")?.focus();
            });
        }
    }, true);
    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !directory.hidden && directoryOpener) {
            const opener = directoryOpener;
            queueMicrotask(() => { if (opener.isConnected) opener.focus(); });
        }
    }, true);

    function improve() {
        const landing = main.querySelector(".cinematic-landing");

        if (landing && !main.querySelector(".readable-intro")) {
            const intro = document.createElement("section");
            intro.className = "readable-intro";
            intro.innerHTML = `
                <h1>VERIDICT - Studio Edition</h1>
                <p>Investigate Indian equities through market research,
                verified evidence, competing AI perspectives,
                probabilistic forecasts and portfolio risk analysis.</p>
                <p>Research and education only. Not investment advice.</p>
                <button class="primary" type="button">
                    Open research instruments
                </button>`;
            intro.querySelector("button").onclick = () => toggle(true);
            landing.after(intro);
        }

        document.getElementById("menu").setAttribute(
            "aria-expanded", String(!directory.hidden)
        );
        const heading = main.querySelector("h1");
        const title = landing ? "VERIDICT - Studio" :
            heading ? `${heading.textContent.trim().replace(/\.$/, "")} - VERIDICT` : "VERIDICT - Studio";
        if (document.title !== title) document.title = title;

        document.querySelectorAll(".cinematic-hit").forEach(button => {
            if (!button.classList.contains("cinematic-module")) {
                button.setAttribute("aria-controls", "directory");
                button.setAttribute("aria-expanded", String(!directory.hidden));
            }
        });

    }

    new MutationObserver(improve).observe(main, {
        childList: true,
        subtree: true
    });

    new MutationObserver(improve).observe(directory, {
        attributes: true,
        attributeFilter: ["hidden"]
    });

    improve();
})();

/* Accessible names based on measured axe-core violations. */
(() => {
    const labels = {
        "ev-file": "Upload evidence document",
        "v16-query": "Search official financial evidence",
        "claim": "Suspicious claim to inspect",
        "f21-text": "Financial event or news for forecast reassessment",
        "f21-shock": "Hypothetical market shock percentage",
        "ev-language": "Explanation language",
        "q-shock": "Market shock percentage",
        "q-company-shock": "Company-specific shock percentage",
        "sl17-shock": "Hypothetical market shock percentage",
        "sl17-horizon": "Scenario horizon in trading sessions",
        "ev-query": "Search uploaded evidence",
        "ev-source": "Original evidence source",
        "v16-url": "Official document URL",
        "s20-text": "Financial event to screen",
        "s20-url": "Official source URL",
        "sl17-text": "Financial event for scenario analysis",
        "sl17-url": "Official scenario source URL"
    };

    function repairLabels() {
        const brand = document.getElementById("brand");

        if (brand) {
            brand.setAttribute(
                "aria-label",
                "VERIDICT MARKET INTELLIGENCE - Open directory"
            );
        }

        for (const [id, label] of Object.entries(labels)) {
            const element = document.getElementById(id);

            if (element) {
                element.setAttribute("aria-label", label);
            }
        }

        const statusIds = [
            "refresh-status",
            "finding",
            "reason",
            "ev-output",
            "v16-output",
            "v11-output",
            "tribunal-output",
            "s20-output",
            "f21-output",
            "f21-event-output",
            "sl17-output",
            "r18-output",
            "calendar-result",
            "history-summary",
            "v15-output",
            "v15-report"
        ];

        for (const id of statusIds) {
            const element = document.getElementById(id);

            if (element) {
                element.setAttribute("aria-live", "polite");
                element.setAttribute("aria-atomic", "false");
            }
        }
    }

    const main = document.getElementById("main");

    new MutationObserver(repairLabels).observe(main, {
        childList: true,
        subtree: true
    });

    repairLabels();
})();
