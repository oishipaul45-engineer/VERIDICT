(function () {
    const previousContent = content;

    Object.keys(groups).forEach(k => delete groups[k]);
    groups["Official universe"] = ["PENDING"];
    names.PENDING = "Awaiting official dataset";

    sector = "Official universe";
    company = "PENDING";
    market = [];
    report = null;

    load = async function () {
        market = [];
        report = null;
        loading = false;
        err = "Awaiting official dataset";
        if (page >= 0) content();
    };

    content = function () {
        previousContent();

        const host = $("content");
        if (!host || page < 0) return;

        const cover = host.querySelector(".studio-cover");
        const coverHTML = cover ? cover.outerHTML : "";

        host.innerHTML = coverHTML + `
            <section class="competition-panel">
                <small>VERIDICT / STRICT COMPETITION MODE</small>
                <h2>Evidence comes first.</h2>
                <p id="competition-status">Checking official dataset...</p>
                <div class="competition-tags">
                    <span>Dataset only</span>
                    <span>No external market data</span>
                    <span>Anonymous companies</span>
                    <span>Paper research</span>
                </div>
            </section>
            <section class="competition-panel">
                <small>LIVE JUDGING / FEED INJECTION</small>
                <h2>Challenge the system.</h2>
                <p>Add a news item, document excerpt, suspicious claim or Market Shock event.</p>
                <textarea id="judge-feed" placeholder="Paste a feed item here..."></textarea>
                <div class="competition-actions">
                    <button class="primary" id="judge-inject">Inject and re-run</button>
                    <button id="judge-rerun">Re-run analysis</button>
                </div>
                <div id="judge-output" aria-live="polite"></div>
            </section>
            <div class="panel">
                <small>RISK DISCLOSURE</small>
                <p>Research and education only. Not investment advice. No real money or brokerage connections.</p>
            </div>`;

        const output = $("judge-output");
        const statusNode = $("competition-status");

        request("/api/competition/status").then(r => {
            if (!statusNode.isConnected) return;
            statusNode.textContent =
                r.dataset_status === "AWAITING_OFFICIAL_DATASET"
                ? "Awaiting the official competition dataset. Market forecasts are disabled."
                : "Official files received. Dataset validation is pending.";
        }).catch(() => {
            statusNode.textContent = "Competition backend unavailable.";
        });

        async function run(inject) {
            const buttons = [
                $("judge-inject"),
                $("judge-rerun")
            ];

            buttons.forEach(b => b.disabled = true);

            output.textContent = "Running security and evidence analysis...";

            try {
                if (inject) {
                    const text = $("judge-feed").value.trim();

                    if (!text) throw Error("Enter a feed item first.");

                    await request("/api/competition/feed", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({text})
                    });

                    if ($("judge-feed")) $("judge-feed").value = "";
                }

                const r = await request("/api/competition/analyse", {
                    method: "POST"
                });

                if (!output.isConnected) return;

                output.innerHTML = `
                    <div class="competition-result">
                        <small>ANALYSIS REVISION ${r.revision}</small>
                        <h2>${esc(r.verdict)}</h2>
                        <div class="competition-metrics">
                            <div><strong>${r.feed_count}</strong><small>Feed items</small></div>
                            <div><strong>${r.quarantined}</strong><small>Quarantined</small></div>
                            <div><strong>${r.pending_verification}</strong><small>Pending verification</small></div>
                        </div>
                        ${r.agents.map(a=>`
                            <article>
                                <h3>${esc(a.name)}</h3>
                                <p>${esc(a.finding)}</p>
                            </article>
                        `).join("")}
                        <h3>Evidence audit</h3>
                        ${r.evidence.map(e=>`
                            <article>
                                <small>${esc(e.id)}</small>
                                <h3>${esc(e.status)}</h3>
                                <p>${esc(e.flags.join(", ") || "No rule matched. Still unverified.")}</p>
                            </article>
                        `).join("")}
                        <small>AUDIT / ${esc(r.audit_id)}</small>
                        <p>${esc(r.limitations)}</p>
                    </div>`;
            } catch(e) {
                output.textContent = e.message;
            } finally {
                buttons.forEach(b => b.disabled = false);
            }
        }

        $("judge-inject").onclick = () => run(true);
        $("judge-rerun").onclick = () => run(false);
    };

    if (page >= 0) render();
    else home();
})();
