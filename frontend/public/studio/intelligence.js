(function(){
    const previous = content;

    content = function(){
        previous();

        if(page!==3) return;

        const host = $("content");
        if(!host) return;

        const symbol = company.endsWith(".NS")
            ? company : company+".NS";

        const panel = document.createElement("section");
        panel.className = "competition-panel intelligence-panel";

        panel.innerHTML = `
            <small>VERIDICT / ADVERSARIAL INTELLIGENCE</small>
            <h2>The evidence decides.</h2>
            <p>Investigation subject: ${esc(symbol)}</p>
            <textarea id="intel-feed"
                placeholder="Optional judge feed item"></textarea>
            <button class="primary" id="intel-run">
                Begin evidence-grounded investigation
            </button>
            <div id="intel-output"></div>
        `;

        host.appendChild(panel);

        $("intel-run").onclick = async function(){
            const button = this;
            const out = $("intel-output");

            button.disabled = true;

            out.innerHTML = `
                <p>Investigating ${esc(symbol)}...</p>
                <p>Bull / Bear / Forensic / Judge</p>
                <small>Sequential model calls may take several minutes.</small>
            `;

            const post = (path,body) => request(path,{
                method:"POST",
                headers:{"Content-Type":"application/json"},
                body:JSON.stringify(body)
            });

            try{
                const text = $("intel-feed").value.trim();

                if(text){
                    await post("/api/studio/feed",{text});
                }

                const r = await post(
                    "/api/intelligence/investigate",
                    {symbol}
                );

                out.innerHTML = `
                    <small>${esc(r.verdict)}</small>
                    <h2>${(r.probability_outperform*100).toFixed(1)}%</h2>
                    <p>Model-estimated probability of outperforming Nifty 50 over 20 trading sessions.</p>

                    <div class="studio-agents">
                    ${r.agents.map(a=>`
                        <article>
                            <small>${esc(a.status)}</small>
                            <h3>${esc(a.name)}</h3>
                            ${a.claims.map(c=>`
                                <p>${esc(c.text)}</p>
                                <small>${c.citations.map(id=>
                                    `<a href="#${esc(id)}">${esc(id)}</a>`
                                ).join(" / ")}</small>
                            `).join("")}
                            ${!a.claims.length?
                                "<p>Insufficient evidence or model unavailable.</p>":""
                            }
                            <p>Rejected claims: ${a.rejected_count}</p>
                        </article>
                    `).join("")}
                    </div>

                    <h3>Evidence register</h3>

                    ${r.evidence.map(e=>`
                        <article class="studio-record" id="${esc(e.id)}">
                            <small>${esc(e.id)}</small>
                            <h3>${esc(e.claim)}</h3>
                            <p>${esc(e.value)}</p>
                            <p>${esc(e.locator)}</p>
                            <small>${esc(JSON.stringify(e.source))}</small>
                        </article>
                    `).join("")}

                    <h3>Security review</h3>
                    <p>Quarantined: ${r.security.quarantined}</p>
                    <p>Pending verification: ${r.security.pending}</p>
                    <p>Forecast modified by feed: No</p>

                    <small>AUDIT ${esc(r.audit_id)}</small>
                    <p>${esc(r.limitations)}</p>
                    <small>${esc(r.disclosure)}</small>
                `;

            }catch(e){
                out.textContent = e.message;
            }finally{
                button.disabled = false;
            }
        };
    };

    if(page>=0) render();
})();
