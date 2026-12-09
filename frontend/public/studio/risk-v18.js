(function () {

    const previous = content;

    content = function () {

        previous.apply(this, arguments);

        if (page !== 6) return;

        const host = document.getElementById("content");

        if (!host || host.querySelector(".risk-v18")) return;

        const panel = document.createElement("section");

        panel.className = "risk-v18";

        panel.innerHTML = `
            <div class="r18-kicker">VERIDICT / QUANTITATIVE RISK / V18</div>
            <h2>Risk beyond the expected.</h2>
            <p>Walk-forward evaluation, portfolio constraints and historical uncertainty.</p>

            <div class="r18-grid">
                <label>Capital (INR)
                    <input id="r18-capital" type="number" value="100000" min="1000">
                </label>
                <label>Position limit (%)
                    <input id="r18-position" type="number" value="10" min="2" max="50">
                </label>
                <label>Sector limit (%)
                    <input id="r18-sector" type="number" value="25" min="5" max="100">
                </label>
                <label>Minimum cash (%)
                    <input id="r18-cash" type="number" value="10" min="0" max="90">
                </label>
                <label>Drawdown budget (%)
                    <input id="r18-drawdown" type="number" value="15" min="2" max="50">
                </label>
                <label>Transaction cost (bps)
                    <input id="r18-cost" type="number" value="20" min="0" max="200">
                </label>
                <label>Rebalance every (sessions)
                    <input id="r18-rebalance" type="number" value="20" min="5" max="60">
                </label>
            </div>

            <button id="r18-run">RUN ADVANCED RISK ANALYSIS</button>

            <div id="r18-output"></div>
        `;

        host.appendChild(panel);

        const get = id => panel.querySelector("#" + id);

        const num = id => Number(get(id).value);

        const safe = value => String(value ?? "")
            .replace(/&/g,"&amp;")
            .replace(/</g,"&lt;")
            .replace(/>/g,"&gt;")
            .replace(/"/g,"&quot;")
            .replace(/'/g,"&#39;");

        const money = value => new Intl.NumberFormat(
            "en-IN", {
                style:"currency",
                currency:"INR",
                maximumFractionDigits:0
            }
        ).format(value);

        const pct = value => Number(value).toFixed(2) + "%";

        const metric = (name,value) => `
            <div class="r18-metric">
                <small>${safe(name)}</small>
                <strong>${safe(value)}</strong>
            </div>`;

        function chart(rows) {

            const all = rows.flatMap(
                x => [x.portfolio_value,x.benchmark_value]
            );

            const low = Math.min(...all);
            const high = Math.max(...all);

            const points = key => rows.map((row,i) => {
                const x = 15 + i / Math.max(1,rows.length-1) * 670;
                const y = 210 - (row[key]-low) /
                    Math.max(1,high-low) * 190;
                return x + "," + y;
            }).join(" ");

            return `
                <svg viewBox="0 0 700 230" class="r18-chart" role="img" aria-label="Portfolio and NIFTY 50 values over time; data follows">
                    <polyline points="${points("benchmark_value")}"
                        fill="none" stroke="#8495AA" stroke-width="2"/>
                    <polyline points="${points("portfolio_value")}"
                        fill="none" stroke="#D9F44C" stroke-width="2.5"/>
                </svg>
                <p>Acid lime: portfolio / Grey: NIFTY 50</p>
                <details><summary>View chart data</summary>
                <table><caption>Portfolio and NIFTY 50 values</caption>
                <thead><tr><th scope="col">Observation</th><th scope="col">Portfolio</th><th scope="col">NIFTY 50</th></tr></thead>
                <tbody>${rows.map((row, i) => `<tr><th scope="row">${i + 1}</th><td>${safe(row.portfolio_value)}</td><td>${safe(row.benchmark_value)}</td></tr>`).join("")}</tbody></table></details>`;
        }

        get("r18-run").onclick = async () => {

            const output = get("r18-output");
            const button = get("r18-run");

            button.disabled = true;
            button.textContent = "EVALUATING UNSEEN MARKET WINDOWS...";

            output.textContent =
                "Optimising rolling training windows and simulating risk...";

            try {

                const result = await request(
                    "/api/risk-v18/analyse",
                    {
                        method:"POST",
                        headers:{"Content-Type":"application/json"},
                        body:JSON.stringify({
                            capital:num("r18-capital"),
                            max_position:num("r18-position")/100,
                            max_sector:num("r18-sector")/100,
                            minimum_cash:num("r18-cash")/100,
                            drawdown_limit:num("r18-drawdown")/100,
                            transaction_cost_bps:num("r18-cost"),
                            rebalance_sessions:num("r18-rebalance")
                        })
                    }
                );

                const b = result.backtest;
                const s = result.simulation;

                output.innerHTML = `
                    <h3>Walk-forward evaluation</h3>
                    <p>${safe(b.test_start)} to ${safe(b.test_end)}</p>

                    <div class="r18-grid">
                        ${metric("Unseen trading sessions",b.observations)}
                        ${metric("Portfolio return",pct(b.portfolio.total_return_pct))}
                        ${metric("Benchmark return",pct(b.benchmark.total_return_pct))}
                        ${metric("Excess return",pct(b.excess_return_pct))}
                        ${metric("Portfolio drawdown",pct(b.portfolio.max_drawdown_pct))}
                        ${metric("Benchmark drawdown",pct(b.benchmark.max_drawdown_pct))}
                        ${metric("Rebalances",b.rebalances.length)}
                        ${metric("Company coverage",result.company_coverage)}
                    </div>

                    ${chart(b.equity_curve)}

                    <p class="r18-warning">
                        Drawdown budget:
                        ${b.drawdown_limit_breached ?
                        "BREACHED during unseen testing" :
                        "Not breached during this test"}
                    </p>

                    <h3>Monte Carlo uncertainty</h3>

                    <div class="r18-grid">
                        ${metric("Simulated paths",s.paths)}
                        ${metric("Horizon",s.horizon_sessions+" sessions")}
                        ${metric("5th percentile",money(s.lower_value))}
                        ${metric("Median outcome",money(s.median_value))}
                        ${metric("95th percentile",money(s.upper_value))}
                        ${metric("Simulated loss probability",pct(s.loss_probability*100))}
                        ${metric("95th percentile drawdown",pct(s.drawdown_95_pct))}
                        ${metric("Current cash allocation",pct(result.cash_pct))}
                    </div>

                    <h3>Historical stress windows</h3>

                    <div class="r18-table">
                        <table>
                            <thead>
                                <tr>
                                    <th>Period</th>
                                    <th>Market</th>
                                    <th>Portfolio scenario</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${result.historical_stress.map(x=>`
                                    <tr>
                                        <td>${safe(x.start)} / ${safe(x.end)}</td>
                                        <td>${pct(x.market_return_pct)}</td>
                                        <td>${pct(x.portfolio_return_pct)}</td>
                                    </tr>
                                `).join("")}
                            </tbody>
                        </table>
                    </div>

                    <h3>Sector allocation</h3>

                    ${Object.entries(result.sector_exposure).map(([name,value])=>`
                        <div class="r18-bar">
                            <span>${safe(name)}</span>
                            <div><i style="width:${Math.max(0,Math.min(100,value))}%"></i></div>
                            <strong>${pct(value)}</strong>
                        </div>
                    `).join("")}

                    <h3>Largest paper positions</h3>

                    <div class="r18-table">
                        <table>
                            <thead>
                                <tr>
                                    <th>Company</th>
                                    <th>Weight</th>
                                    <th>Amount</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${result.allocations.slice(0,15).map(x=>`
                                    <tr>
                                        <td>${safe(x.symbol)}</td>
                                        <td>${pct(x.weight_pct)}</td>
                                        <td>${money(x.amount)}</td>
                                    </tr>
                                `).join("")}
                            </tbody>
                        </table>
                    </div>

                    <h3>Methodology and limitations</h3>

                    <ul>
                        ${result.limitations.map(x=>`<li>${safe(x)}</li>`).join("")}
                    </ul>

                    <button id="r18-export">EXPORT RISK REPORT</button>
                `;

                get("r18-export").onclick = () => {

                    const blob = new Blob(
                        [JSON.stringify(result,null,2)],
                        {type:"application/json"}
                    );

                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");

                    a.href = url;
                    a.download = "VERIDICT-Risk-V18.json";
                    a.click();

                    setTimeout(()=>URL.revokeObjectURL(url),1000);
                };

            } catch(error) {

                output.textContent =
                    "Risk analysis unavailable: " + error.message;

            } finally {

                button.disabled = false;
                button.textContent = "RUN ADVANCED RISK ANALYSIS";
            }
        };
    };
})();
