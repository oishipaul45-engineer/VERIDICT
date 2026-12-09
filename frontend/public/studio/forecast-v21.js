(function(){

    function mount(){

        if(typeof page === "undefined" || page !== 4) return;

        const host = document.getElementById("content");

        if(!host || host.querySelector(".forecast-v21")) return;

        const panel = document.createElement("section");

        panel.className = "forecast-v21";

        panel.innerHTML = `
            <div class="f21-kicker">VERIDICT / FORECAST INTELLIGENCE / V21</div>

            <h2>Probability, not promises.</h2>

            <p>Model reliability, historical context and verified event reassessment.</p>

            <button id="f21-run">EXAMINE FORECAST</button>

            <div id="f21-output"></div>

            <h3>Verified event reassessment</h3>

            <label>Exact official document quotation</label>
            <textarea id="f21-text"></textarea>

            <label>Official source URL</label>
            <input id="f21-url" placeholder="https://...">

            <label>Hypothetical market shock (%)</label>
            <input id="f21-shock" type="number" min="-20" max="20" value="-2">

            <button id="f21-event">REASSESS SCENARIO</button>

            <div id="f21-event-output"></div>
        `;

        host.appendChild(panel);

        const get = id => panel.querySelector("#"+id);

        const symbol = () => {
            const s = String(company);
            return s.endsWith(".NS") ? s : s+".NS";
        };

        const safe = value => String(value ?? "")
            .replace(/&/g,"&amp;")
            .replace(/</g,"&lt;")
            .replace(/>/g,"&gt;")
            .replace(/"/g,"&quot;")
            .replace(/'/g,"&#39;");

        const pct = value =>
            value == null ? "Unavailable" :
            (Number(value)*100).toFixed(2)+"%";

        const metric = (name,value) => `
            <div class="f21-metric">
                <small>${safe(name)}</small>
                <strong>${safe(value)}</strong>
            </div>`;

        const limits = values =>
            `<ul>${(values||[]).map(x=>`<li>${safe(x)}</li>`).join("")}</ul>`;

        async function run(button,output,action){

            button.disabled = true;
            output.textContent = "Analysing forecast reliability...";

            try{
                await action();
            }catch(error){
                output.textContent = error.message;
            }finally{
                button.disabled = false;
            }
        }

        get("f21-run").onclick = () => run(
            get("f21-run"),
            get("f21-output"),
            async()=>{

                const r = await request(
                    "/api/forecast-v21/explain/"+encodeURIComponent(symbol())
                );

                if(r.status !== "available"){

                    get("f21-output").textContent =
                        "No validated production forecast available for this company.";

                    return;
                }

                const v = r.model_validation;
                const h = r.historical_base_rate;

                get("f21-output").innerHTML = `
                    <h3>${safe(r.decision.replaceAll("_"," ").toUpperCase())}</h3>

                    <div class="f21-grid">
                        ${metric("Production probability",pct(r.production_probability))}
                        ${metric("Forecast horizon",r.horizon_sessions+" sessions")}
                        ${metric("Brier skill vs baseline",pct(v.brier_skill))}
                        ${metric("Historical test accuracy",pct(v.test_accuracy))}
                        ${metric("Data freshness",r.stale?"Stale or unconfirmed":"Current")}
                        ${metric("Market data as of",r.market_data_as_of)}
                    </div>

                    <div class="f21-track">
                        <i style="width:${r.production_probability*100}%"></i>
                    </div>

                    <h3>Historical context</h3>

                    <div class="f21-table">
                        <table>
                            <thead>
                                <tr>
                                    <th>Sessions</th>
                                    <th>Company</th>
                                    <th>Market</th>
                                    <th>Relative</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${r.historical_context.map(x=>`
                                    <tr>
                                        <td>${x.sessions}</td>
                                        <td>${x.company_return_pct}%</td>
                                        <td>${x.market_return_pct}%</td>
                                        <td>${x.relative_return_pct}%</td>
                                    </tr>
                                `).join("")}
                            </tbody>
                        </table>
                    </div>

                    ${h?`
                        <h3>Historical outperformance frequency</h3>

                        <div class="f21-grid">
                            ${metric("Historical frequency",pct(h.historical_outperformance_rate))}
                            ${metric("Historical windows",h.observations)}
                            ${metric("95% historical frequency interval",pct(h.lower_95)+" to "+pct(h.upper_95))}
                        </div>
                    `:""}

                    <h3>Model limitations</h3>

                    ${limits(r.limitations)}
                `;
            }
        );

        get("f21-event").onclick = () => run(
            get("f21-event"),
            get("f21-event-output"),
            async()=>{

                const r = await request(
                    "/api/forecast-v21/reassess",
                    {
                        method:"POST",
                        headers:{"Content-Type":"application/json"},
                        body:JSON.stringify({
                            symbol:symbol(),
                            text:get("f21-text").value.trim(),
                            source_url:get("f21-url").value.trim(),
                            market_shock_pct:Number(get("f21-shock").value)
                        })
                    }
                );

                if(r.status !== "verified_passage_scenario_completed"){

                    get("f21-event-output").textContent =
                        r.reason || r.status;

                    return;
                }

                get("f21-event-output").innerHTML = `
                    <h3>Verified passage scenario</h3>

                    <div class="f21-grid">
                        ${metric("Production probability",pct(r.production_probability_before))}
                        ${metric("Neutral scenario",pct(r.neutral_scenario.scenario_probability_outperform))}
                        ${metric("Event scenario",pct(r.event_scenario.scenario_probability_outperform))}
                        ${metric("Scenario probability change",r.scenario_probability_change_pp+" pp")}
                        ${metric("Estimated scenario return",r.event_scenario.estimated_return_pct+"%")}
                        ${metric("Production forecast","Unchanged")}
                    </div>

                    ${limits(r.limitations)}
                `;
            }
        );
    }

    let scheduled = false;

    function schedule(){

        if(scheduled) return;

        scheduled = true;

        requestAnimationFrame(()=>{

            scheduled = false;
            mount();
        });
    }

    new MutationObserver(schedule).observe(
        document.body,
        {childList:true,subtree:true}
    );

    schedule();

})();
