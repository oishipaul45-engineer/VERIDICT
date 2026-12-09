(function(){
    const previous=content;

    content=function(){
        previous();

        if(page!==2 && page!==5) return;

        const host=$("content");
        if(!host) return;

        const symbol=company.endsWith(".NS")
            ?company:company+".NS";

        const panel=document.createElement("section");
        panel.className="competition-panel sentinel-v13";

        panel.innerHTML=`
            <small>VERIDICT / INTELLIGENCE LAB</small>
            <h2>${page===2
                ?"Can you fool the system?"
                :"When the market changes."
            }</h2>

            <p>Submit a market announcement, news claim or suspicious message. The engine screens it before allowing further research.</p>

            <label>Market event or research input</label>
            <textarea id="v13-text" rows="6"
                placeholder="Enter a market announcement or suspicious message..."></textarea>

            <label>Original source URL (optional)</label>
            <input id="v13-source" type="url"
                placeholder="https://...">

            <div class="v13-actions">
                <button class="primary" id="v13-event">
                    Analyse event
                </button>

                <button id="v13-benchmark">
                    Run 120 security tests
                </button>
            </div>

            <div id="v13-output"></div>
        `;

        host.appendChild(panel);

        const out=$("v13-output");

        const probability=f=>
            f && Number.isFinite(Number(f.probability_outperform))
                ?(Number(f.probability_outperform)*100).toFixed(2)+"%"
                :"Not available";

        $("v13-event").onclick=async()=>{
            const text=$("v13-text").value.trim();

            if(text.length<5){
                out.textContent="Enter a market event first.";
                return;
            }

            out.textContent="Screening event...";

            try{
                const r=await request("/api/sentinel-v13/event",{
                    method:"POST",
                    headers:{"Content-Type":"application/json"},
                    body:JSON.stringify({
                        symbol,
                        text,
                        source_url:$("v13-source").value
                    })
                });

                if(!panel.isConnected) return;

                out.innerHTML=`
                    <section class="v13-result">
                        <small>EVENT CLASSIFICATION</small>
                        <h3>${esc(r.event_category)}</h3>

                        <strong class="${r.status==="quarantined"
                            ?"v13-warning":"v13-neutral"}">
                            ${r.status==="quarantined"
                                ?"QUARANTINED"
                                :r.status==="security_review_required"?"SECURITY REVIEW REQUIRED":"AWAITING VERIFICATION"}
                        </strong>

                        <p>${esc(r.decision)}</p>

                        ${r.flags.map(f=>`
                            <div class="v13-check">
                                ${esc(f.replaceAll("_"," "))}
                            </div>
                        `).join("")}

                        <div class="v13-grid">
                            <article>
                                <small>Previous probability</small>
                                <h2>${probability(r.forecast_before)}</h2>
                            </article>

                            <article>
                                <small>Current probability</small>
                                <h2>${probability(r.forecast_after)}</h2>
                            </article>
                        </div>

                        <p>Forecast protected from unverified input.</p>

                        ${r.research_checks.length?`
                            <h3>What should be investigated?</h3>
                            ${r.research_checks.map(c=>`
                                <div class="v13-check">${esc(c)}</div>
                            `).join("")}
                        `:""}

                        <p>${esc(r.limitations)}</p>
                        <small>Audit: ${esc(r.audit_id)}</small>
                    </section>
                `;

            }catch(e){
                if(panel.isConnected) out.textContent=e.message;
            }
        };

        $("v13-benchmark").onclick=async()=>{
            out.textContent="Running security regression tests...";

            try{
                const r=await request("/api/sentinel-v13/benchmark");

                if(!panel.isConnected) return;

                out.innerHTML=`
                    <section class="v13-result">
                        <small>SECURITY REGRESSION REPORT</small>
                        <h3>${r.total} test cases</h3>

                        <div class="v13-grid">
                            <article>
                                <small>Attack detection</small>
                                <h2>${r.detection_rate_pct.toFixed(1)}%</h2>
                            </article>

                            <article>
                                <small>False positive rate</small>
                                <h2>${r.false_positive_rate_pct.toFixed(1)}%</h2>
                            </article>

                            <article>
                                <small>Attacks blocked</small>
                                <h2>${r.true_positive}/${r.attack_cases}</h2>
                            </article>

                            <article>
                                <small>Attacks missed</small>
                                <h2>${r.false_negative}</h2>
                            </article>
                        </div>

                        <h3>Performance by attack category</h3>

                        ${Object.entries(r.breakdown).map(([k,v])=>`
                            <div class="v13-check">
                                <span>${esc(k.replaceAll("_"," "))}</span>
                                <strong>${v.correct}/${v.total}</strong>
                            </div>
                        `).join("")}

                        <h3>Failed tests</h3>

                        ${r.failures.length
                            ?r.failures.map(f=>`
                                <article class="v13-failure">
                                    <p>${esc(f.text)}</p>
                                    <small>${esc(f.category)}</small>
                                </article>
                            `).join("")
                            :"<p>No failures in this regression suite.</p>"
                        }

                        <p>${esc(r.limitations)}</p>
                    </section>
                `;

            }catch(e){
                if(panel.isConnected) out.textContent=e.message;
            }
        };
    };

    if(page>=0) render();
})();
