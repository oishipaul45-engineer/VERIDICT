(function(){
    const previous=content;

    content=function(){
        previous();

        if(page!==6) return;

        const host=$("content");
        if(!host) return;

        const old=$("q-run");

        if(old){
            old.closest(".competition-panel")?.remove();
        }

        const panel=document.createElement("section");
        panel.className="competition-panel risk-v8";

        panel.innerHTML=`
            <small>VERIDICT / PORTFOLIO INTELLIGENCE</small>
            <h2>Protect what you invest.</h2>
            <p>Explore a virtual investment portfolio with clear risk limits.</p>

            <div class="risk-fields">
                <label>Starting investment (INR)
                    <input id="risk-capital" type="number"
                        min="1000" value="100000">
                </label>

                <label>Maximum in one company (%)
                    <input id="risk-position" type="number"
                        min="1" max="100" value="10">
                </label>

                <label>Maximum in one industry (%)
                    <input id="risk-sector" type="number"
                        min="1" max="100" value="25">
                </label>

                <label>Minimum cash reserve (%)
                    <input id="risk-cash" type="number"
                        min="0" max="100" value="10">
                </label>

                <label>Historical loss limit (%)
                    <input id="risk-limit" type="number"
                        min="1" max="80" value="15">
                </label>
            </div>

            <p>The engine can increase your virtual cash reserve to reduce historical losses. This does not guarantee protection against future losses.</p>

            <button class="primary" id="risk-run">
                Build virtual portfolio
            </button>

            <div id="risk-output"></div>
        `;

        host.appendChild(panel);

        const money=v=>new Intl.NumberFormat("en-IN",{
            style:"currency",
            currency:"INR",
            maximumFractionDigits:0
        }).format(v);

        const pct=v=>Number(v).toFixed(2)+"%";

        const val=id=>Number($(id).value);

        const bar=(label,value,color)=>`
            <div class="risk-bar">
                <div class="risk-bar-label">
                    <span>${esc(label)}</span>
                    <strong>${pct(value)}</strong>
                </div>
                <div class="risk-track">
                    <div style="width:${Math.min(100,Math.max(0,value))}%;background:${color}"></div>
                </div>
            </div>
        `;

        $("risk-run").onclick=async function(){
            const btn=this;
            const out=$("risk-output");

            btn.disabled=true;
            out.textContent="Calculating portfolio risk...";

            try{
                const r=await request("/api/risk-v8/optimize",{
                    method:"POST",
                    headers:{
                        "Content-Type":"application/json"
                    },
                    body:JSON.stringify({
                        capital:val("risk-capital"),
                        max_position:val("risk-position")/100,
                        max_sector:val("risk-sector")/100,
                        minimum_cash:val("risk-cash")/100,
                        drawdown_limit:val("risk-limit")/100
                    })
                });

                if(!panel.isConnected) return;

                out.innerHTML=`
                    <div class="risk-metrics">
                        <article>
                            <small>VIRTUAL CASH RESERVE</small>
                            <h2>${money(r.cash_amount)}</h2>
                            <p>${pct(r.cash_pct)} of your portfolio</p>
                        </article>

                        <article>
                            <small>BIGGEST HISTORICAL FALL</small>
                            <h2>${pct(r.after.maximum_drawdown_pct)}</h2>
                            <p>Largest past decline from a previous high</p>
                        </article>

                        <article>
                            <small>ESTIMATED BAD-DAY LOSS</small>
                            <h2>${money(r.daily_var_amount)}</h2>
                            <p>Historical 95% daily risk estimate</p>
                        </article>

                        <article>
                            <small>AVERAGE EXTREME-DAY LOSS</small>
                            <h2>${money(r.daily_expected_shortfall_amount)}</h2>
                            <p>Average loss in the worst 5% of historical days</p>
                        </article>
                    </div>

                    <section class="risk-section">
                        <h3>How much risk was reduced?</h3>

                        ${bar(
                            "Before additional cash protection",
                            r.before.maximum_drawdown_pct,
                            "#8495AA"
                        )}

                        ${bar(
                            "After additional cash protection",
                            r.after.maximum_drawdown_pct,
                            "#D9F44C"
                        )}

                        <p>${r.cash_added_for_risk
                            ?"The engine increased cash to meet your historical loss limit."
                            :"The original allocation already met your historical loss limit."
                        }</p>
                    </section>

                    <section class="risk-section">
                        <h3>Where your money goes</h3>

                        ${r.allocation.map(a=>`
                            ${bar(
                                a.symbol.replace(".NS",""),
                                a.weight_pct,
                                "#D9F44C"
                            )}
                            <small>${money(a.amount)} / ${esc(a.sector)}</small>
                        `).join("")}

                        ${bar("Cash reserve",r.cash_pct,"#8495AA")}
                    </section>

                    <section class="risk-section">
                        <h3>Industry exposure</h3>

                        ${Object.entries(r.sector_exposure_pct).map(
                            ([k,v])=>bar(k,v,"#D9F44C")
                        ).join("")}
                    </section>

                    <section class="risk-section">
                        <h3>What if the market crashes?</h3>
                        <p>Hypothetical scenarios, not predictions.</p>

                        <div class="risk-metrics">
                            ${r.stress_tests.map(s=>`
                                <article>
                                    <small>${esc(s.name)}</small>
                                    <h2 class="risk-loss">-${money(s.estimated_loss)}</h2>
                                    <p>Estimated portfolio change: ${pct(s.portfolio_change_pct)}</p>
                                    <p>Remaining: ${money(s.remaining_value)}</p>
                                </article>
                            `).join("")}
                        </div>
                    </section>

                    <section class="risk-section">
                        <h3>Risk checks</h3>

                        ${Object.entries(r.checks).map(([k,v])=>`
                            <div class="risk-check">
                                <span>${esc(k.replaceAll("_"," "))}</span>
                                <strong>${v?"PASS":"FAIL"}</strong>
                            </div>
                        `).join("")}
                    </section>

                    <p>Based on ${r.historical_sessions} historical trading sessions.</p>
                    <p>${esc(r.limitations)}</p>
                    <small>${esc(r.disclosure)}</small>
                `;

            }catch(e){
                if(panel.isConnected){
                    out.textContent=e.message;
                }
            }finally{
                btn.disabled=false;
            }
        };
    };

    if(page>=0) render();
})();
