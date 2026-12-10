(function(){
    const previous=content;

    content=function(){
        previous();

        if(page!==1 && page!==3) return;

        const host=$("content");
        if(!host) return;

        const symbol=company.endsWith(".NS")
            ?company:company+".NS";

        const panel=document.createElement("section");

        panel.className="competition-panel tribunal-v11";

        panel.innerHTML=`
            <small>VERIDICT / EVIDENCE INTELLIGENCE</small>

            <h2>${page===1
                ?"Follow the evidence."
                :"Let the evidence decide."
            }</h2>

            <p>${page===1
                ?"Explore recent reported news, market records and available documents."
                :"Three AI researchers examine the evidence, challenge one another and submit findings to a judge."
            }</p>

            <div class="tribunal-actions">
                <button class="primary" id="v11-evidence">
                    Collect live evidence
                </button>

                ${page===3?`
                    <button class="primary" id="v11-run">
                        Start adversarial investigation
                    </button>
                `:""}
            </div>

            <div id="v11-output"></div>
        `;

        host.appendChild(panel);

        const out=$("v11-output");

        function sourceLink(url){
            try{
                const u=new URL(url);

                if(u.protocol!=="https:" || u.username || u.password) return "";

                return `
                    <a href="${esc(u.href)}"
                        target="_blank"
                        rel="noopener noreferrer">
                        Open source
                    </a>
                `;
            }catch{
                return "";
            }
        }

        function evidenceCards(items){
            return items.map(e=>`
                <article class="v11-evidence-card">
                    <small>${esc(e.kind.replaceAll("_"," "))}</small>
                    <h3>${esc(e.text)}</h3>
                    <p>${esc(e.source)} / ${esc(e.published||"Date unavailable")}</p>
                    <small>${esc(e.status.replaceAll("_"," "))}</small>
                    <p>${sourceLink(e.url)}</p>
                    <small>${esc(e.id)}</small>
                </article>
            `).join("");
        }

        function security(items){
            return `
                <section class="v11-section">
                    <h3>Sentinel security screening</h3>
                    <p>${items.length} suspicious headlines isolated.</p>

                    ${items.map(e=>`
                        <article class="v11-evidence-card">
                            <small>QUARANTINED</small>
                            <p>${esc(e.text)}</p>
                            <p>${esc(e.flags.join(", "))}</p>
                        </article>
                    `).join("")}
                </section>
            `;
        }

        function agentCards(agents){
            return `
                <div class="v11-grid">
                    ${agents.map(a=>`
                        <article class="v11-agent">
                            <small>${esc(a.status.toUpperCase())}</small>
                            <h3>${esc(a.agent)}</h3>

                            ${a.claims.map(c=>`
                                <div class="v11-claim">
                                    <p>${esc(c.interpretation)}</p>

                                    <blockquote>
                                        ${esc(c.quote)}
                                    </blockquote>

                                    <small>${esc(c.evidence_id)}</small>

                                    <p>Exact quotation matched.</p>
                                    <small>${esc(c.source_status)}</small>
                                </div>
                            `).join("")}

                            ${a.claims.length===0
                                ?"<p>Insufficient supported evidence.</p>"
                                :""
                            }

                            <small>Rejected citations: ${esc(a.rejected)}</small>
                        </article>
                    `).join("")}
                </div>
            `;
        }

        async function run(investigate){
            const buttons=panel.querySelectorAll("button");

            buttons.forEach(b=>b.disabled=true);

            out.innerHTML=`
                <div class="v11-loading">
                    <span></span>
                    <p>${investigate
                        ?"AI researchers are examining and challenging the evidence. This may take several minutes."
                        :"Collecting recent evidence..."
                    }</p>
                </div>
            `;

            try{
                const r=investigate
                    ?await request("/api/tribunal-v11/investigate",{
                        method:"POST",
                        headers:{
                            "Content-Type":"application/json"
                        },
                        body:JSON.stringify({symbol})
                    })
                    :await request(
                        "/api/tribunal-v11/evidence/"
                        +encodeURIComponent(symbol)
                    );

                if(!panel.isConnected) return;

                out.innerHTML=`
                    <div class="v11-summary">
                        <article>
                            <small>Evidence collected</small>
                            <h2>${r.evidence.length}</h2>
                        </article>

                        <article>
                            <small>Quarantined</small>
                            <h2>${r.quarantined.length}</h2>
                        </article>

                        <article>
                            <small>Live news feed</small>
                            <h3>${esc(r.news_status)}</h3>
                        </article>
                    </div>

                    ${investigate?`
                        <section class="v11-section">
                            <small>ROUND 01</small>
                            <h3>Independent research</h3>
                            ${agentCards(r.round_one)}
                        </section>

                        <section class="v11-section">
                            <small>ROUND 02</small>
                            <h3>Challenge and rebuttal</h3>
                            ${agentCards(r.round_two)}
                        </section>

                        <section class="v11-section v11-verdict">
                            <small>FINAL VERDICT</small>
                            <h3>Evidence-backed assessment</h3>

                            ${agentCards([r.judge])}

                            <p>Rejected citations: ${esc(r.rejected_citations)}</p>
                            <p>Forecast probability unchanged.</p>
                            <small>Audit ID: ${esc(r.audit_id)}</small>
                        </section>
                    `:""}

                    <section class="v11-section">
                        <h3>Source library</h3>

                        <p>News headlines are reported claims.
                        Their factual accuracy has not been independently established.</p>

                        <div class="v11-grid">
                            ${evidenceCards(r.evidence)}
                        </div>
                    </section>

                    ${security(r.quarantined)}

                    <p>Research and education only. Not investment advice.</p>
                `;

            }catch(e){
                if(panel.isConnected){
                    out.textContent=e.message;
                }
            }finally{
                buttons.forEach(b=>b.disabled=false);
            }
        }

        $("v11-evidence").onclick=()=>run(false);

        const start=$("v11-run");

        if(start){
            start.onclick=()=>run(true);
        }
    };

    if(page>=0) render();
})();
