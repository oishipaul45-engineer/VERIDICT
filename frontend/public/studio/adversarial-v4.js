(function(){
    const previous = content;

    content = function(){
        previous();

        if(page!==3 && page!==4) return;

        const host = $("content");
        if(!host) return;

        const symbol = company.endsWith(".NS")
            ? company : company+".NS";

        const panel = document.createElement("section");
        panel.className = "competition-panel";

        if(page===4){
            panel.innerHTML = `
                <small>VERIDICT / MODEL EVALUATION</small>
                <h2>Intelligence, measured.</h2>
                <p>Real benchmark results. No fabricated accuracy.</p>
                <button class="primary" id="v4-eval">
                    Inspect model championship
                </button>
                <div id="v4-eval-out"></div>
            `;

            host.appendChild(panel);

            $("v4-eval").onclick = async function(){
                const out = $("v4-eval-out");

                try{
                    const r = await request("/api/v4/evaluation");

                    out.innerHTML = Object.entries(r).map(([name,m])=>`
                        <article class="studio-record">
                            <small>${esc(name.toUpperCase())}</small>
                            <h3>${esc(m.model)}</h3>
                            <p>Brier score: ${Number(m.mean_brier ?? m.brier).toFixed(5)}</p>
                            <p>Accuracy: ${(100*Number(m.mean_accuracy ?? m.accuracy)).toFixed(2)}%</p>
                            <p>Baseline Brier: ${Number(m.mean_baseline_brier ?? m.baseline_brier).toFixed(5)}</p>
                            <p>${name==="production"?"PRODUCTION MODEL":"EXPERIMENTAL / NOT DEPLOYED"}</p>
                        </article>
                    `).join("");
                }catch(e){
                    out.textContent=e.message;
                }
            };

            return;
        }

        host.querySelectorAll(".intelligence-panel").forEach(
            e=>e.remove()
        );

        const old = $("live-action");
        if(old) old.closest(".competition-panel")?.remove();

        panel.innerHTML = `
            <small>VERIDICT / ADVERSARIAL INTELLIGENCE V4</small>
            <h2>Every claim must survive.</h2>
            <p>Independent investigations, rebuttals, citation checks and final adjudication.</p>
            <p>Subject: ${esc(symbol)}</p>

            <textarea id="v4-feed"
                placeholder="Optional judge feed or suspicious market claim"></textarea>

            <button class="primary" id="v4-run">
                Convene the adversarial tribunal
            </button>

            <button id="v4-test">
                Run citation integrity tests
            </button>

            <div id="v4-output"></div>
        `;

        host.appendChild(panel);

        const post = (path,body)=>request(path,{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify(body)
        });

        const agentCard = a=>`
            <article class="studio-record">
                <small>${esc(a.status)} / ${esc(a.model)}</small>
                <h3>${esc(a.name)}</h3>
                ${a.claims.map(c=>`
                    <p>${esc(c.text)}</p>
                    ${c.citations.map(id=>`
                        <blockquote>${esc(c.quotes[id])}</blockquote>
                        <a href="#v4-${esc(id)}">${esc(id)}</a>
                    `).join("")}
                `).join("")}
                ${!a.claims.length?"<p>Agent abstained.</p>":""}
                <small>Rejected claims: ${esc(a.rejected_count)}</small>
            </article>
        `;

        $("v4-test").onclick = async function(){
            const out = $("v4-output");

            try{
                const r = await request("/api/v4/self-test");

                out.innerHTML = `
                    <h2>${esc(r.passed)}/${esc(r.total)} tests passed</h2>
                    ${Object.entries(r.tests).map(([k,v])=>`
                        <article class="studio-record">
                            ${esc(k.replaceAll("_"," "))}
                            <strong>${v?"PASS":"FAIL"}</strong>
                        </article>
                    `).join("")}
                    <small>Synthetic citation integrity tests</small>
                `;
            }catch(e){
                out.textContent=e.message;
            }
        };

        $("v4-run").onclick = async function(){
            const btn = this;
            const out = $("v4-output");

            btn.disabled = true;

            out.innerHTML = `
                <h3>Tribunal in session.</h3>
                <p>Independent investigations, rebuttals and adjudication.</p>
                <small>Up to six Gemini calls. Please allow several minutes.</small>
            `;

            try{
                const text = $("v4-feed").value.trim();

                if(text){
                    await post("/api/studio/feed",{text});
                }

                const r = await post(
                    "/api/v4/tribunal",{symbol}
                );

                out.innerHTML = `
                    <small>${esc(r.verdict)}</small>
                    <h2>${(r.probability_outperform*100).toFixed(1)}%</h2>
                    <p>Statistical estimate of outperforming Nifty 50 over 20 sessions. Not a trade signal.</p>

                    <h3>01 / Independent investigations</h3>
                    <div class="studio-agents">
                        ${r.agents.map(agentCard).join("")}
                    </div>

                    <h3>02 / Adversarial rebuttals</h3>
                    ${r.debate.map(agentCard).join("") || "<p>Debate withheld because investigations were incomplete.</p>"}

                    <h3>03 / Independent adjudication</h3>
                    ${agentCard(r.judge)}

                    <h3>04 / Evidence dependency</h3>
                    ${r.survival.map(s=>`
                        <article class="studio-record">
                            <small>Remove ${esc(s.removed_evidence)}</small>
                            <h3>${s.survival_pct===null?"Unavailable":esc(s.survival_pct)+"%"}</h3>
                            <p>${esc(s.remaining_claims)}/${esc(s.total_claims)} claims retain all citations</p>
                        </article>
                    `).join("")}

                    <h3>05 / Evidence register</h3>
                    ${r.evidence.map(e=>`
                        <article class="studio-record" id="v4-${esc(e.id)}">
                            <small>${esc(e.id)}</small>
                            <h3>${esc(e.claim)}</h3>
                            <p>${esc(e.value)}</p>
                            <p>${esc(e.locator)}</p>
                            <small>${esc(JSON.stringify(e.source))}</small>
                        </article>
                    `).join("")}

                    <h3>06 / Security</h3>
                    <p>Quarantined: ${esc(r.security.quarantined)}</p>
                    <p>Pending verification: ${esc(r.security.pending)}</p>
                    <p>Raw judge feed excluded from model context.</p>
                    <p>Numerical forecast unchanged by feed.</p>
                    <small>AUDIT / ${esc(r.audit_id)}</small>
                    <p>${esc(r.limitations)}</p>
                    <p>${esc(r.disclosure)}</p>
                `;

            }catch(e){
                out.textContent=e.message;
            }finally{
                btn.disabled=false;
            }
        };
    };

    if(page>=0) render();
})();
