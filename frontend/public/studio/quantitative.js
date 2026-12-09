(function(){
    const previous = content;

    const num = (v,d=2) => Number(v).toFixed(d);

    function graph(data){
        if(!data.length) return "";

        const values = data.flatMap(r=>[r.company,r.benchmark]);
        const min = Math.min(...values);
        const max = Math.max(...values);
        const span = max-min || 1;

        const path = key => data.map((r,i)=>
            `${i===0?"M":"L"}${20+i/(data.length-1)*760},${210-(r[key]-min)/span*180}`
        ).join(" ");

        return `<svg viewBox="0 0 800 240" style="width:100%" role="img" aria-label="Selected company and NIFTY 50 comparison; data follows">
            <path d="${path("benchmark")}" stroke="#8495AA" stroke-width="2" fill="none"/>
            <path d="${path("company")}" stroke="#D9F44C" stroke-width="3" fill="none"/>
        </svg>
        <small>
<span class="market-legend">
    <span><i class="legend-dot company-dot"></i>Selected company</span>
    <span><i class="legend-dot market-dot"></i>Overall market (Nifty 50)</span>
</span>
</small>
<details><summary>View chart data</summary><table><caption>Company and NIFTY 50 comparison</caption>
<thead><tr><th scope="col">Observation</th><th scope="col">Company</th><th scope="col">NIFTY 50</th></tr></thead>
<tbody>${data.map((row,i)=>`<tr><th scope="row">${i+1}</th><td>${num(row.company)}</td><td>${num(row.benchmark)}</td></tr>`).join('')}</tbody></table></details>`;
    }

    content = function(){
        previous();

        if(![0,1,4,5,6,7].includes(page)) return;

        const host = $("content");

        if(!host) return;

        const current = page;
        const symbol = company.endsWith(".NS") ? company : company+".NS";

        const panel = document.createElement("section");
        panel.className = "competition-panel quantitative-panel";

        const heading = {
            0:"Market intelligence.",
            1:"Source fingerprints.",
            4:"Model evidence.",
            5:"Market shock simulator.",
            6:"Constrained paper portfolio.",
            7:"Historical market replay."
        };

        panel.innerHTML = `
            <small>VERIDICT / QUANTITATIVE RESEARCH</small>
            <h2>${heading[current]}</h2>
            ${current===5?`
                <label>Benchmark shock (%)</label>
                <input id="q-shock" type="number" min="-40" max="40" value="-5">
                <label>Additional company shock (%)</label>
                <input id="q-company-shock" type="number" min="-40" max="40" value="0">
            `:""}
            ${current===6?`
                <label>Paper capital (INR)</label>
                <input id="q-capital" type="number" value="100000" min="1">
                <label>Maximum position (%)</label>
                <input id="q-position" type="number" value="10" min="5" max="25">
                <label>Maximum sector (%)</label>
                <input id="q-sector" type="number" value="25" min="20" max="50">
                <label>Cash reserve (%)</label>
                <input id="q-cash" type="number" value="20" min="0" max="80">
                <label>Drawdown warning threshold (%)</label>
                <input id="q-dd" type="number" value="15" min="1" max="50">
            `:""}
            <button id="q-run" class="primary">Run research</button>
            <div id="q-result"></div>
            <small>Research and education only. Paper trading only. Not investment advice.</small>
        `;

        host.appendChild(panel);

        const output = $("q-result");

        async function run(){
            const btn = $("q-run");

            btn.disabled=true;
            output.textContent="Computing from historical market data...";

            const post=(path,body)=>request(path,{
                method:"POST",
                headers:{"Content-Type":"application/json"},
                body:JSON.stringify(body)
            });

            try{
                if(current===5){
                    const r=await post("/api/research/shock",{
                        symbol,
                        market_shock_pct:Number($("q-shock").value),
                        company_shock_pct:Number($("q-company-shock").value)
                    });

                    output.innerHTML=`
                        <small>HYPOTHETICAL SCENARIO</small>
                        <h2>${num(r.estimated_impact_pct)}%</h2>
                        <p>Historical beta: ${num(r.historical_beta)}</p>
                        <p>Scenario price: INR ${num(r.scenario_price)}</p>
                        <p>${esc(r.limitations)}</p>
                    `;
                }else if(current===6){
                    const r=await post("/api/research/portfolio",{
                        capital:Number($("q-capital").value),
                        max_position:Number($("q-position").value)/100,
                        max_sector:Number($("q-sector").value)/100,
                        cash_fraction:Number($("q-cash").value)/100,
                        drawdown_limit:Number($("q-dd").value)/100
                    });

                    output.innerHTML=`
                        <h3>${esc(r.risk_gate)}</h3>
                        <p>Historical annualized volatility: ${num(r.annualized_volatility_pct)}%</p>
                        <p>Historical maximum drawdown: ${num(r.historical_max_drawdown_pct)}%</p>
                        <p>Cash: ${num(r.cash_pct)}%</p>
                        ${r.allocations.map(a=>`
                            <article class="studio-record">
                                <strong>${esc(a.symbol)}</strong>
                                <p>${num(a.weight_pct)}% / INR ${num(a.paper_amount)}</p>
                                <div class="q-bar"><i style="width:${a.weight_pct}%"></i></div>
                            </article>
                        `).join("")}
                        <h3>Sector exposure</h3>
                        ${r.sectors.map(s=>`<p>${esc(s.sector)}: ${num(s.weight_pct)}%</p>`).join("")}
                        <h3>Stress tests</h3>
                        ${r.stress_tests.map(s=>`<p>${esc(s.scenario)}: ${num(s.portfolio_impact_pct)}%</p>`).join("")}
                        <p>${esc(r.limitations)}</p>
                    `;
                }else if(current===7){
                    const r=await request("/api/research/replay/"+encodeURIComponent(symbol));

                    output.innerHTML=`
                        <h3>${esc(symbol)} / ${r.sessions} sessions</h3>
                        ${graph(r.observations)}
                        <p>${esc(r.method)}. Based on past performance. Future returns may differ.</p>
                    `;
                }else{
                    const r=await request("/api/research/company/"+encodeURIComponent(symbol));

                    output.innerHTML=`
                        <h3>${esc(symbol)}</h3>
                        ${current===0?graph(r.history):""}
                        ${current===4?`
                            <small>MODEL ESTIMATE / 20 TRADING SESSIONS</small>
                            <h2>${num(r.forecast.probability_outperform*100,1)}%</h2>
                            <p>Estimated probability of outperforming Nifty 50.</p>
                        `:""}
                        <p>Relative 20-session return: ${num(r.relative_return_pct_points)} percentage points</p>
                        ${r.evidence.map(e=>`
                            <article class="studio-record">
                                <small>${esc(e.id)}</small>
                                <h3>${esc(e.claim)}</h3>
                                <p>${esc(e.value)}</p>
                                <small>${esc(e.locator)}</small>
                                <p>${esc(JSON.stringify(e.source))}</p>
                            </article>
                        `).join("")}
                        <p>${esc(r.limitations)}</p>
                    `;
                }
            }catch(e){
                output.textContent=e.message;
            }finally{
                btn.disabled=false;
            }
        }

        $("q-run").onclick=run;
    };

    if(page>=0) render();
})();
