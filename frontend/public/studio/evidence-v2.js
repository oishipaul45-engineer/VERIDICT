(function(){
    const previous = content;

    content = function(){
        previous();

        if(![1,4].includes(page)) return;

        const host = $("content");
        if(!host) return;

        const symbol = company.endsWith(".NS")
            ? company : company+".NS";

        const panel = document.createElement("section");
        panel.className = "competition-panel evidence-v2";

        const current = page;

        panel.innerHTML = current===1 ? `
            <small>VERIDICT / DOCUMENT INTELLIGENCE</small>
            <h2>Evidence DNA 2.0</h2>
            <p>Research subject: ${esc(symbol)}</p>

            <label for="ev-file">Company filing, report or news document</label>
            <input id="ev-file" type="file"
                accept=".pdf,.txt,.md,.csv,.json,.xlsx" aria-describedby="ev-file-help">
            <small id="ev-file-help">PDF, text, Markdown, CSV, JSON or Excel; maximum 1 MB.</small>

            <label for="ev-source">Original source URL or publication reference</label>
            <input id="ev-source" type="text"
                placeholder="Enter the original source">

            <button id="ev-upload" class="primary">
                Inspect document
            </button>

            <hr>

            <input id="ev-query"
                placeholder="Search revenue, debt, growth or risks">

            <button id="ev-search" class="primary">
                Retrieve evidence
            </button>

            <div id="ev-output"></div>

            <small>Uploaded sources are not automatically authenticated.</small>
        ` : `
            <small>VERIDICT / ACCESSIBLE RESEARCH</small>
            <h2>Understand the forecast.</h2>

            <select id="ev-language">
                <option value="en">English</option>
                <option value="bn">বাংলা</option>
                <option value="hi">हिन्दी</option>
            </select>

            <button id="ev-explain" class="primary">
                Explain
            </button>

            <button id="ev-speak">Listen</button>

            <p id="ev-output"></p>
        `;

        host.appendChild(panel);

        const output = $("ev-output");

        const post = (path,body) => request(path,{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify(body)
        });

        async function execute(button,fn){
            button.disabled = true;
            output.lang = "en";
            output.textContent = "Processing...";

            try{
                await fn();
            }catch(e){
                output.textContent = e.message;
            }finally{
                button.disabled = false;
            }
        }

        if(current===1){

            $("ev-upload").onclick = function(){
                execute(this,async()=>{
                    const file = $("ev-file").files[0];
                    const source = $("ev-source").value.trim();

                    $("ev-file").setAttribute("aria-invalid", String(!file || file.size > 1024*1024));
                    $("ev-source").setAttribute("aria-invalid", String(!source));
                    $("ev-file").setAttribute("aria-describedby", "ev-file-help ev-output");
                    $("ev-source").setAttribute("aria-describedby", "ev-output");

                    if(!file || !source){
                        throw Error("Choose a document and enter its source");
                    }

                    if(file.size > 1024*1024){
                        throw Error("Maximum inspection size is 1 MB");
                    }

                    const encoded = await new Promise((resolve,reject)=>{
                        const reader = new FileReader();
                        reader.onload = ()=>resolve(
                            String(reader.result).split(",")[1]
                        );
                        reader.onerror = reject;
                        reader.readAsDataURL(file);
                    });

                    const r = await post("/api/evidence/inspect-document",{
                        symbol,
                        filename:file.name,
                        source,
                        content_base64:encoded
                    });

                    output.innerHTML = `
                        <h3>Document inspected</h3>
                        <p>Passages: ${esc(r.passages)}</p>
                        <p>Quarantined: ${esc(r.quarantined)}</p>
                        <small>${esc(r.sha256)}</small>
                        <p>${esc(r.message)}</p>
                    `;
                });
            };

            $("ev-search").onclick = function(){
                execute(this,async()=>{
                    const query = $("ev-query").value.trim();

                    if(!query) throw Error("Enter a research query");

                    const r = await post("/api/evidence/search",{
                        symbol,query
                    });

                    output.innerHTML = r.results.length
                        ? r.results.map(e=>`
                            <article class="studio-record">
                                <small>${esc(e.id)}</small>
                                <h3>${esc(e.filename)}</h3>
                                <p>${esc(e.text)}</p>
                                <small>${esc(e.locator)}</small>
                                <p>${esc(e.source)}</p>
                                <small>Source authenticity unverified</small>
                            </article>
                        `).join("")
                        : "<p>No matching indexed passages.</p>";
                });
            };

        }else{

            let explanation = "";

            $("ev-explain").onclick = function(){
                execute(this,async()=>{
                    const lang = $("ev-language").value;

                    const r = await request(
                        "/api/evidence/explain/"+
                        encodeURIComponent(symbol)+"/"+lang
                    );

                    explanation = r.text;
                    output.lang = lang;
                    output.textContent = explanation;
                });
            };

            $("ev-speak").onclick = function(){
                if(!explanation) return;

                if(!("speechSynthesis" in window)){
                    output.textContent = "Voice playback is unavailable.";
                    return;
                }

                const lang = {
                    en:"en-IN",
                    bn:"bn-IN",
                    hi:"hi-IN"
                }[$("ev-language").value];

                const utterance = new SpeechSynthesisUtterance(explanation);

                utterance.lang = lang;
                utterance.rate = 0.9;

                speechSynthesis.cancel();
                speechSynthesis.speak(utterance);
            };
        }
    };

    if(page>=0) render();
})();
