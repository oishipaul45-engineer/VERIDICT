(function () {

    const previous = content;

    content = function () {

        previous.apply(this, arguments);

        if (page !== 5) return;

        const host = document.getElementById("content");

        if (!host || host.querySelector(".shocklab-v17")) return;

        const panel = document.createElement("section");

        panel.className = "shocklab-v17";

        panel.innerHTML = `
            <div class="sl17-kicker">
                VERIDICT / EVENT INTELLIGENCE / V17
            </div>

            <h2>Every shock leaves a trace.</h2>

            <p class="sl17-muted">
                Financial event screening, historical sensitivity,
                sector exposure and conditional market scenarios.
            </p>

            <label>Financial event</label>

            <textarea id="sl17-text"
                placeholder="Describe a financial event or paste an exact official filing quotation."></textarea>

            <label>Official source URL</label>

            <input id="sl17-url"
                placeholder="https://www.rbi.org.in/...">

            <div class="sl17-controls">

                <div>
                    <label>Hypothetical market shock (%)</label>
                    <input id="sl17-shock" type="number"
                        min="-20" max="20" step="0.5" value="-2">
                </div>

                <div>
                    <label>Horizon</label>
                    <select id="sl17-horizon">
                        <option value="1">1 session</option>
                        <option value="5" selected>5 sessions</option>
                        <option value="10">10 sessions</option>
                        <option value="20">20 sessions</option>
                    </select>
                </div>

            </div>

            <button id="sl17-run">RUN SHOCK INTELLIGENCE</button>

            <div id="sl17-output"></div>
        `;

        host.appendChild(panel);

        const get = id => panel.querySelector("#" + id);

        const safe = value => String(value ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");

        const signed = value => {
            const n = Number(value);
            return (n > 0 ? "+" : "") + n.toFixed(2) + "%";
        };

        const metric = (label, value) => `
            <div class="sl17-metric">
                <small>${safe(label)}</small>
                <strong>${safe(value)}</strong>
            </div>`;

        get("sl17-run").onclick = async () => {

            const output = get("sl17-output");
            const button = get("sl17-run");

            const text = get("sl17-text").value.trim();

            if (text.length < 5) {
                output.textContent = "Enter a financial event.";
                return;
            }

            button.disabled = true;
            button.textContent = "ANALYSING MARKET EXPOSURE...";

            output.textContent =
                "Screening event and evaluating historical market data...";

            try {

                const result = await request(
                    "/api/shocklab-v17/analyse",
                    {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json"
                        },
                        body: JSON.stringify({
                            symbol: company + ".NS",
                            text,
                            source_url: get("sl17-url").value.trim(),
                            market_shock_pct: Number(get("sl17-shock").value),
                            horizon: Number(get("sl17-horizon").value)
                        })
                    }
                );

                if (result.status === "blocked") {

                    output.innerHTML = `
                        <div class="sl17-blocked">
                            <h3>EVENT BLOCKED</h3>
                            <p>${safe(result.reason)}</p>
                            <p>${safe((result.security.flags || []).join(", "))}</p>
                            <p>Production forecast unchanged.</p>
                        </div>`;

                    return;
                }

                const s = result.scenario;
                const a = result.authentication || {};

                const maxImpact = Math.max(
                    1,
                    ...result.sector_impacts.map(
                        x => Math.abs(x.estimated_impact_pct)
                    )
                );

                output.innerHTML = `
                    <div class="sl17-report">

                        <div class="sl17-kicker">
                            ${safe(result.event_category)} /
                            ${safe(result.symbol)}
                        </div>

                        <h3>Source authentication</h3>

                        <div class="sl17-grid">
                            ${metric("Verification", a.status)}
                            ${metric("Original quotation",
                                a.event_content_verified ? "Verified" : "Unverified")}
                            ${metric("Production forecast", "Unchanged")}
                        </div>

                        <h3>Company-specific scenario</h3>

                        <div class="sl17-grid">
                            ${metric("Estimated return", signed(s.estimated_return_pct))}
                            ${metric("Market beta", s.beta)}
                            ${metric("Scenario outperformance",
                                (s.scenario_probability_outperform * 100).toFixed(1) + "%")}
                            ${metric("Scenario loss probability",
                                (s.scenario_probability_loss * 100).toFixed(1) + "%")}
                            ${metric("Annual volatility", s.annualized_volatility_pct + "%")}
                            ${metric("Historical observations", s.observations)}
                        </div>

                        <h3>90% scenario interval</h3>

                        <div class="sl17-interval">
                            <span>${signed(s.lower_90_pct)}</span>
                            <strong>${signed(s.estimated_return_pct)}</strong>
                            <span>${signed(s.upper_90_pct)}</span>
                        </div>

                        <p class="sl17-muted">
                            4,000 residual-resampling simulations.
                            Conditional scenario, not a calibrated forecast.
                        </p>

                        <h3>Cross-sector market exposure</h3>

                        ${result.sector_impacts.map(row => `
                            <div class="sl17-sector">
                                <span>${safe(row.sector)}</span>
                                <div class="sl17-track">
                                    <i style="width:${Math.abs(row.estimated_impact_pct) / maxImpact * 100}%;
                                    background:${row.estimated_impact_pct < 0 ? "#D87878" : "#D9F44C"}"></i>
                                </div>
                                <strong>${signed(row.estimated_impact_pct)}</strong>
                            </div>
                        `).join("")}

                        <h3>Historical shock comparisons</h3>

                        <div class="sl17-table-wrap">
                            <table>
                                <thead>
                                    <tr>
                                        <th>Historical window</th>
                                        <th>Market</th>
                                        <th>Company</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    ${result.historical_matches.map(row => `
                                        <tr>
                                            <td>${safe(row.start)} to ${safe(row.end)}</td>
                                            <td>${signed(row.market_return_pct)}</td>
                                            <td>${signed(row.company_return_pct)}</td>
                                        </tr>
                                    `).join("")}
                                </tbody>
                            </table>
                        </div>

                        <h3>Research limitations</h3>

                        <ul>
                            ${result.limitations.map(
                                x => `<li>${safe(x)}</li>`
                            ).join("")}
                        </ul>

                        <p class="sl17-muted">
                            Audit: ${safe(result.audit_id)}
                            / Data as of ${safe(result.data_as_of)}
                        </p>

                        <button id="sl17-download">
                            DOWNLOAD RESEARCH REPORT
                        </button>

                    </div>`;

                get("sl17-download").onclick = () => {

                    const blob = new Blob(
                        [JSON.stringify(result, null, 2)],
                        {type: "application/json"}
                    );

                    const url = URL.createObjectURL(blob);

                    const link = document.createElement("a");

                    link.href = url;
                    link.download = "VERIDICT-ShockLab-" + result.symbol + ".json";

                    link.click();

                    setTimeout(() => URL.revokeObjectURL(url), 1000);
                };

            } catch (error) {

                output.textContent =
                    "ShockLab unavailable: " + error.message;

            } finally {

                button.disabled = false;
                button.textContent = "RUN SHOCK INTELLIGENCE";
            }
        };
    };
})();
