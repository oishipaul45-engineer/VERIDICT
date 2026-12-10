(function(){
    const previous = content;

    content = function(){
        previous();

        if(page !== 1) return;

        const host = document.getElementById("content");

        if(!host || host.querySelector(".official-v16")) return;

        const panel = document.createElement("section");
        panel.className = "official-v16";

        panel.innerHTML = `
            <div class="v16-eyebrow">
                VERIDICT / SOURCE INTELLIGENCE
            </div>
            <h2>Official Evidence Vault</h2>
            <p>Retrieve financial documents directly from approved
            exchange and regulatory domains.</p>

            <div id="v16-stats" class="v16-grid">
                Loading evidence status...
            </div>

            <div class="v16-label">OFFICIAL PDF URL</div>
            <input id="v16-url"
                placeholder="https://nsearchives.nseindia.com/...pdf">

            <button id="v16-import">
                Retrieve &amp; screen document
            </button>

            <div class="v16-label">SEARCH FINANCIAL EVIDENCE</div>
            <input id="v16-query"
                value="revenue profit EPS debt risk">

            <button id="v16-search">
                Search evidence
            </button>

            <div id="v16-output"></div>

            <small>
                Official-host retrieval is not independent
                confirmation of every claim. Publication date
                and company identity require separate verification.
                Research and education only.
            </small>
        `;

        host.appendChild(panel);

        const output = panel.querySelector("#v16-output");

        function officialLink(value) {
            const hosts = new Set([
                "nseindia.com", "www.nseindia.com", "nsearchives.nseindia.com", "archives.nseindia.com",
                "bseindia.com", "www.bseindia.com", "rbi.org.in", "www.rbi.org.in", "rbidocs.rbi.org.in",
                "sebi.gov.in", "www.sebi.gov.in"
            ]);
            if (typeof value !== "string" || /[\s\\\u0000-\u001f]/.test(value)) return "";
            try {
                const url = new URL(value);
                if (url.protocol !== "https:" || url.username || url.password || url.port || !hosts.has(url.hostname)) return "";
                return esc(url.href);
            } catch {
                return "";
            }
        }

        const post = (path,body) => request(
            "/api/official-v16/"+path,
            {
                method:"POST",
                headers:{"Content-Type":"application/json"},
                body:JSON.stringify(body)
            }
        );

        async function status(){
            try{
                const s = await request(
                    "/api/official-v16/status"
                );

                panel.querySelector("#v16-stats").innerHTML = `
                    <div><strong>${esc(s.documents)}</strong>
                    <span>Documents</span></div>
                    <div><strong>${esc(s.screened_passages)}</strong>
                    <span>Screened passages</span></div>
                    <div><strong>${esc(s.quarantined_passages)}</strong>
                    <span>Quarantined</span></div>
                `;
            }catch(e){
                panel.querySelector("#v16-stats").textContent =
                    e.message;
            }
        }

        panel.querySelector("#v16-import").onclick = async function(){
            this.disabled = true;
            output.textContent =
                "Retrieving PDF and screening financial passages...";

            try{
                const result = await post("import",{
                    symbol:company+".NS",
                    url:panel.querySelector("#v16-url").value.trim()
                });

                output.innerHTML = `
                    <div class="v16-result">
                        <strong>${esc(result.status)}</strong>
                        <pre>${esc(JSON.stringify(result,null,2))}</pre>
                    </div>
                `;

                await status();

            }catch(e){
                output.textContent = e.message;
            }finally{
                this.disabled = false;
            }
        };

        panel.querySelector("#v16-search").onclick = async function(){
            this.disabled = true;

            try{
                const result = await post("search",{
                    symbol:company+".NS",
                    query:panel.querySelector("#v16-query").value,
                    limit:8
                });

                output.innerHTML = result.evidence.length
                    ? result.evidence.map((r,i)=>`
                        <article class="v16-result">
                            <div class="v16-eyebrow">
                                ${esc(r.publisher)} / PAGE ${esc(r.page)}
                            </div>
                            <p>${esc(r.text)}</p>
                            <small>${esc(r.id)}</small>
                            <div>
                                ${officialLink(r.url) ? `<a href="${officialLink(r.url)}"
                                   target="_blank"
                                   rel="noopener noreferrer">
                                   Open original document
                                </a>` : "<span>Original source link unavailable.</span>"}
                                <button data-verify="${i}">
                                    Verify quotation
                                </button>
                            </div>
                            <div id="v16-check-${i}"></div>
                        </article>
                    `).join("")
                    : "No screened evidence for this company.";

                output.querySelectorAll("[data-verify]").forEach(b=>{
                    b.onclick = async ()=>{
                        const i = Number(b.dataset.verify);
                        const r = result.evidence[i];

                        try{
                            const v = await post("verify",{
                                passage_id:r.id,
                                quotation:r.text.slice(0,150)
                            });

                            output.querySelector(
                                "#v16-check-"+i
                            ).textContent = v.usable
                                ? "Exact quotation and document hash verified."
                                : "Verification failed.";

                        }catch(e){
                            output.querySelector(
                                "#v16-check-"+i
                            ).textContent = e.message;
                        }
                    };
                });

            }catch(e){
                output.textContent = e.message;
            }finally{
                this.disabled = false;
            }
        };

        status();
    };
})();
