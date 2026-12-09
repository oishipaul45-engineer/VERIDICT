(function(){
    const original = content;

    content = function(){
        original();

        if(page < 0) return;

        const host = $("content");

        if(!host) return;

        if(page === 1 || page === 2 || page === 3 || page === 7){
            const panel = document.createElement("section");
            panel.className = "competition-panel";

            const titles = {
                1:"Document evidence",
                2:"Persistent security review",
                3:"Gemini adversarial tribunal",
                7:"Research audit history"
            };

            panel.innerHTML = `
                <small>VERIDICT / RESEARCH ENGINE</small>
                <h2>${titles[page]}</h2>
                ${page!==7?'<textarea id="live-input" placeholder="Enter research query or judge feed item"></textarea>':''}
                <button id="live-action" class="primary">
                    ${page===1?"Search evidence":page===2?"Inspect feed":page===3?"Run AI Tribunal":"Load audit history"}
                </button>
                <div id="live-result"></div>
            `;

            host.appendChild(panel);

            const activePage = page;

            $("live-action").onclick = async function(){
                const button = this;
                const out = $("live-result");

                button.disabled = true;
                out.textContent = "Processing research...";

                const post = (path,body) => request(path,{
                    method:"POST",
                    headers:{"Content-Type":"application/json"},
                    ...(body?{body:JSON.stringify(body)}:{})
                });

                try{
                    let r;
                    const text = $("live-input")?.value.trim() || "";

                    if(activePage===1){
                        if(!text) throw Error("Enter a search query");
                        r = await post("/api/studio/search",{query:text});
                    }

                    if(activePage===2){
                        if(!text) throw Error("Enter a feed item");
                        r = await post("/api/studio/feed",{text});
                    }

                    if(activePage===3){
                        if(text){
                            await post("/api/studio/feed",{text});
                        }

                        r = await post("/api/studio/ai-analyse");
                    }

                    if(activePage===7){
                        r = await request("/api/studio/audits");
                    }

                    if(r.agents){
                        out.innerHTML = `
                            <h2>${esc(r.verdict)}</h2>
                            <div class="studio-agents">
                                ${r.agents.map(a=>`
                                    <article>
                                        <small>${esc(a.status || "")}</small>
                                        <h3>${esc(a.name)}</h3>
                                        <p>${esc(a.finding)}</p>
                                    </article>
                                `).join("")}
                            </div>
                            <small>AUDIT: ${esc(r.audit_id)}</small>
                        `;
                    }else{
                        out.innerHTML = "<pre>"+esc(JSON.stringify(r,null,2))+"</pre>";
                    }

                }catch(e){
                    out.textContent = e.message;
                }finally{
                    button.disabled = false;
                }
            };
        }
    };

    load();
})();
