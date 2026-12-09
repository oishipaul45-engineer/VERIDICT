(function(){

    function mount(){

        if(typeof page === "undefined") return;
        if(page !== 1 && page !== 2) return;

        const host = document.getElementById("content");

        if(!host || host.querySelector(".security-v20")) return;

        const panel = document.createElement("section");

        panel.className = "security-v20";

        panel.innerHTML = `
            <div class="s20-kicker">VERIDICT / TRUST INTELLIGENCE / V20</div>
            <h2>Trust nothing. Verify everything.</h2>
            <p>Security screening, document integrity and original passage verification.</p>

            <label>Financial claim or submitted event</label>
            <textarea id="s20-text" placeholder="Paste a financial claim or exact quotation"></textarea>

            <label>Source URL</label>
            <input id="s20-url" placeholder="https://...">

            <div class="s20-actions">
                <button id="s20-inspect">SCREEN EVENT</button>
                <button id="s20-docs">AUDIT DOCUMENTS</button>
                <button id="s20-bench">SECURITY BENCHMARK</button>
            </div>

            <div id="s20-output"></div>
        `;

        host.appendChild(panel);

        const get = id => panel.querySelector("#"+id);

        const safe = x => String(x ?? "")
            .replace(/&/g,"&amp;")
            .replace(/</g,"&lt;")
            .replace(/>/g,"&gt;")
            .replace(/"/g,"&quot;")
            .replace(/'/g,"&#39;");

        const symbol = () => {
            const value = String(company);
            return value.endsWith(".NS") ? value : value+".NS";
        };

        const metric = (name,value) => `
            <div class="s20-metric">
                <small>${safe(name)}</small>
                <strong>${safe(value)}</strong>
            </div>`;

        async function run(button, action){

            button.disabled = true;

            get("s20-output").textContent =
                "Verifying evidence and security controls...";

            try {
                await action();
            } catch(error){
                get("s20-output").textContent =
                    "Request failed: "+error.message;
            } finally {
                button.disabled = false;
            }
        }

        get("s20-inspect").onclick = () => run(
            get("s20-inspect"), async()=>{

                const result = await request(
                    "/api/security-v20/inspect",
                    {
                        method:"POST",
                        headers:{"Content-Type":"application/json"},
                        body:JSON.stringify({
                            symbol:symbol(),
                            text:get("s20-text").value.trim(),
                            source_url:get("s20-url").value.trim()
                        })
                    }
                );

                get("s20-output").innerHTML = `
                    <h3>${safe(result.decision.replaceAll("_"," ").toUpperCase())}</h3>
                    <div class="s20-grid">
                        ${metric("Source",result.source.status)}
                        ${metric("Security",result.security.status)}
                        ${metric("Production forecast","Unchanged")}
                    </div>
                    <p>Flags: ${safe((result.security.flags||[]).join(", ")||"None detected")}</p>
                    <p>Audit ID: ${safe(result.audit_id)}</p>
                    <p>Publication date and company identity require separate authentication.</p>
                `;
            }
        );

        get("s20-bench").onclick = () => run(
            get("s20-bench"), async()=>{

                const result = await request(
                    "/api/security-v20/benchmark"
                );

                get("s20-output").innerHTML = `
                    <h3>Adversarial regression report</h3>
                    <div class="s20-grid">
                        ${metric("Synthetic cases",result.cases)}
                        ${metric("Detection rate",(result.detection_rate*100).toFixed(1)+"%")}
                        ${metric("False positive rate",(result.false_positive_rate*100).toFixed(1)+"%")}
                        ${metric("URL validation",result.url_tests_passed+"/"+result.url_tests_total)}
                        ${metric("Missed attacks",result.false_negative)}
                        ${metric("Incorrect blocks",result.false_positive)}
                    </div>
                    <p>Developer-authored regression cases. Not an independent security certification.</p>
                    <pre>${safe(JSON.stringify(result.failures,null,2))}</pre>
                `;
            }
        );

        get("s20-docs").onclick = () => run(
            get("s20-docs"), async()=>{

                const result = await request(
                    "/api/security-v20/documents/"+encodeURIComponent(symbol())
                );

                get("s20-output").innerHTML = `
                    <h3>Document integrity audit</h3>

                    ${result.documents.length ? result.documents.map(d=>`
                        <article class="s20-document">
                            <h4>${safe(d.status)}</h4>
                            <p>${safe(d.source_url)}</p>
                            <div class="s20-grid">
                                ${metric("Pages inspected",d.pages??0)}
                                ${metric("Extractable pages",d.extractable_pages??0)}
                                ${metric("Hash integrity",d.hash_verified?"Verified":"Unverified")}
                            </div>
                            <pre>${safe(JSON.stringify(d.findings||[],null,2))}</pre>
                        </article>
                    `).join(""):"<p>No verified official documents available for this company.</p>"}

                    <h3>Original passage verification</h3>

                    ${result.passages.map((r,i)=>`
                        <article class="s20-document">
                            <small>${safe(r.id)} / ${safe(r.locator)}</small>
                            <p>${safe(r.text.slice(0,350))}</p>
                            <button data-verify="${i}">VERIFY PASSAGE</button>
                            <div id="s20-verify-${i}"></div>
                        </article>
                    `).join("")}
                `;

                panel.querySelectorAll("[data-verify]").forEach(button=>{

                    button.onclick = async()=>{

                        const i = Number(button.dataset.verify);
                        const row = result.passages[i];
                        const output = get("s20-verify-"+i);

                        button.disabled = true;

                        try{

                            const verified = await request(
                                "/api/security-v20/citation",
                                {
                                    method:"POST",
                                    headers:{"Content-Type":"application/json"},
                                    body:JSON.stringify({
                                        symbol:symbol(),
                                        evidence_id:row.id,
                                        quotation:row.text.slice(0,100)
                                    })
                                }
                            );

                            output.textContent =
                                verified.status+" / Audit: "+verified.audit_id;

                        }catch(error){

                            output.textContent = error.message;

                        }finally{

                            button.disabled = false;
                        }
                    };
                });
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
