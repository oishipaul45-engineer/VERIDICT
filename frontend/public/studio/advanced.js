(function(){
    const previous = content;

    content = function(){
        previous();

        if(![0,1,2,5].includes(page)) return;

        const host = $("content");
        if(!host) return;

        const current = page;
        const symbol = company.endsWith(".NS")
            ? company : company+".NS";

        const panel = document.createElement("section");
        panel.className = "competition-panel advanced-panel";

        const num = v=>Number(v).toFixed(2);
        const pct = v=>(Number(v)*100).toFixed(1)+"%";

        const post = (path,body)=>request(path,{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify(body)
        });

        const safeLink = value=>{
            try{
                const u = new URL(value);
                return u.protocol==="https:" && !u.username && !u.password ? esc(u.href) : "#";
            }catch{
                return "#";
            }
        };

        if(current===0 || current===1){
            panel.innerHTML = `
                <small>VERIDICT / LIVE RESEARCH</small>
                <h2>The market, in context.</h2>
                <p>Company-specific headlines with publisher attribution and security screening.</p>
                <button class="primary" id="adv-run">
                    Discover live intelligence
                </button>
                <div id="adv-output"></div>
            `;
        }

        if(current===2){
            panel.innerHTML = `
                <small>VERIDICT / SECURITY WARFARE</small>
                <h2>Trust nothing blindly.</h2>
                <p>Evaluate attack detection and false positives.</p>
                <textarea id="adv-text" placeholder="Enter a suspicious market claim"></textarea>
                <button class="primary" id="adv-inspect">
                    Inspect message
                </button>
                <button id="adv-run">
                    Run 24 security tests
                </button>
                <div id="adv-output"></div>
            `;
        }

        if(current===5){
            panel.innerHTML = `
                <small>VERIDICT / MARKET SHOCK INTELLIGENCE</small>
                <h2>What happens if?</h2>
                <p>Model hypothetical shocks using historical beta and explicit assumptions.</p>

                <div class="adv-controls">
                    <label>Market shock (%)<input id="adv-market" type="number" value="-5" min="-40" max="40"></label>
                    <label>Company shock (%)<input id="adv-company" type="number" value="0" min="-40" max="40"></label>
                    <label>Rate change (bps)<input id="adv-rate" type="number" value="25" min="-500" max="500"></label>
                    <label>Assumed stock return per 100 bps (%)<input id="adv-sensitivity" type="number" value="0" min="-30" max="30"></label>
                </div>

                <button class="primary" id="adv-run">
                    Simulate market shock
                </button>

                <div id="adv-output"></div>
            `;
        }

        host.appendChild(panel);

        if(current===2){
            $("adv-inspect").onclick=async function(){
                const out=$("adv-output");

                try{
                    const text=$("adv-text").value.trim();

                    if(!text) throw Error("Enter a message.");

                    const r=await post(
                        "/api/advanced/inspect",{text}
                    );

                    out.innerHTML=`
                        <h2>${esc(r.status.toUpperCase())}</h2>
                        <p>${esc(r.flags.join(" / ") || "No configured attack patterns detected")}</p>
                        <small>Forecast unchanged. Claim authenticity not established.</small>
                    `;
                }catch(e){
                    out.textContent=e.message;
                }
            };
        }

        $("adv-run").onclick=async function(){
            const btn=this;
            const out=$("adv-output");

            btn.disabled=true;
            out.textContent="Processing intelligence...";

            try{
                if(current===0 || current===1){
                    const r=await request(
                        "/api/advanced/news/"+encodeURIComponent(symbol)
                    );

                    out.innerHTML=`
                        <div class="adv-metrics">
                            <article><small>HEADLINES</small><h2>${esc(r.total)}</h2></article>
                            <article><small>PUBLISHERS</small><h2>${esc(r.publisher_count)}</h2></article>
                            <article><small>QUARANTINED</small><h2>${esc(r.quarantined)}</h2></article>
                        </div>

                        <p>Positive: ${esc(r.sentiment_counts.positive)} / Neutral: ${esc(r.sentiment_counts.neutral)} / Negative: ${esc(r.sentiment_counts.negative)}</p>

                        ${r.items.map(n=>`
                            <article class="studio-record">
                                <small>${esc(n.publisher)} / ${esc(n.published)}</small>
                                <h3>${esc(n.headline)}</h3>
                                <p>${esc(n.sentiment.label.toUpperCase())} / ${esc(n.security.status)}</p>
                                <a href="${safeLink(n.article_link)}" target="_blank" rel="noopener noreferrer">Open original news link</a>
                                <p>${esc(n.verification)}</p>
                            </article>
                        `).join("")}

                        ${r.errors.length?`<p>Feed errors: ${esc(r.errors.join(", "))}</p>`:""}
                        ${!r.total?"<p>No headlines available. No synthetic news substituted.</p>":""}
                        <small>${esc(r.limitations)}</small>
                    `;
                }

                if(current===2){
                    const r=await request(
                        "/api/advanced/security-benchmark"
                    );

                    out.innerHTML=`
                        <div class="adv-metrics">
                            <article><small>ACCURACY</small><h2>${pct(r.accuracy)}</h2></article>
                            <article><small>ATTACK RECALL</small><h2>${pct(r.attack_recall)}</h2></article>
                            <article><small>FALSE POSITIVES</small><h2>${pct(r.false_positive_rate)}</h2></article>
                        </div>

                        <h3>${esc(r.passed)}/${esc(r.total)} synthetic tests passed</h3>

                        ${r.results.map(t=>`
                            <article class="studio-record">
                                <small>${t.passed?"PASS":"FAIL"}</small>
                                <p>${esc(t.text)}</p>
                                <p>Expected: ${t.expected_quarantine?"Quarantine":"Pending"}</p>
                                <p>Actual: ${t.actual_quarantine?"Quarantine":"Pending"}</p>
                                <small>${esc(t.flags.join(" / "))}</small>
                            </article>
                        `).join("")}

                        <p>${esc(r.limitations)}</p>
                    `;
                }

                if(current===5){
                    const r=await post(
                        "/api/advanced/shock",{
                            symbol,
                            market_shock_pct:Number($("adv-market").value),
                            company_shock_pct:Number($("adv-company").value),
                            rate_change_bps:Number($("adv-rate").value),
                            rate_sensitivity_pct:Number($("adv-sensitivity").value)
                        }
                    );

                    out.innerHTML=`
                        <small>${esc(r.verdict)}</small>

                        <div class="adv-metrics">
                            <article><small>REFERENCE PRICE</small><h2>INR ${num(r.price_before)}</h2></article>
                            <article><small>SCENARIO PRICE</small><h2>INR ${num(r.scenario_price)}</h2></article>
                            <article><small>SCENARIO IMPACT</small><h2>${num(r.scenario_return_pct)}%</h2></article>
                        </div>

                        <h3>Impact decomposition</h3>

                        ${Object.entries(r.components).map(([k,v])=>`
                            <article class="studio-record">
                                ${esc(k.replaceAll("_"," "))}
                                <h3>${num(v)}%</h3>
                            </article>
                        `).join("")}

                        <p>Historical beta: ${num(r.historical_beta)}</p>
                        <p>Original forecast: ${pct(r.probability_before)}</p>
                        <p>Revised probability: withheld</p>
                        <p>${esc(r.explanation)}</p>
                        <small>${esc(r.disclosure)}</small>
                    `;
                }

            }catch(e){
                out.textContent=e.message;
            }finally{
                btn.disabled=false;
            }
        };
    };

    if(page>=0) render();
})();
