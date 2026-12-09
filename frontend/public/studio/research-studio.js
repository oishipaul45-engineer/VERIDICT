(function(){
    const oldContent = content;

    const titles = [
        "Dataset observatory.",
        "Follow the evidence.",
        "Inspect the threat.",
        "The market on trial.",
        "Measure uncertainty.",
        "Challenge the scenario.",
        "Control the exposure.",
        "Revisit the record."
    ];

    const descriptions = [
        "Index only the files supplied by the competition organisers.",
        "Retrieve exact document passages with traceable source identifiers.",
        "Screen suspicious instructions, promotional pressure and repeated claims.",
        "Re-run the analytical review using the persistent judge feed.",
        "Forecasts remain disabled until official market fields are validated.",
        "Submit a hypothetical or judge-provided event for security review.",
        "Portfolio calculations require validated official price histories.",
        "Inspect previous analysis revisions and audit records."
    ];

    function panel(body){
        return `<section class="competition-panel">${body}</section>`;
    }

    function record(r){
        return `<article class="studio-record">
          <small>${esc(r.id || r.audit_id || "")}</small>
          <h3>${esc(r.title || r.filename || r.verdict || r.status || "")}</h3>
          <p>${esc(r.text || r.locator || "")}</p>
        </article>`;
    }

    content = function(){
        oldContent();

        if(page < 0) return;

        const host = $("content");
        const cover = host.querySelector(".studio-cover");
        const selectedPage = page;

        let body = `
          <small>VERIDICT / COMPETITION RESEARCH</small>
          <h2>${titles[page]}</h2>
          <p>${descriptions[page]}</p>`;

        if(page === 0){
            body += `
              <button class="primary" id="studio-action">Index official dataset</button>
              <p>Place organiser-provided files in data/official before indexing.</p>`;
        }

        if(page === 1){
            body += `
              <textarea id="studio-input" placeholder="Search the official documents"></textarea>
              <button class="primary" id="studio-action">Retrieve evidence</button>`;
        }

        if(page === 2 || page === 3 || page === 5){
            body += `
              <textarea id="studio-input" placeholder="Enter a feed item or judge-provided event"></textarea>
              <button class="primary" id="studio-action">${page===3?"Inject and re-run":"Inspect and record"}</button>
              <button id="studio-rerun">Re-run analysis</button>`;
        }

        if(page === 4 || page === 6){
            body += `
              <div class="studio-await">
                <small>RESEARCH GATE / LOCKED</small>
                <h2>Awaiting validated market data.</h2>
                <p>No fabricated prices, probabilities or allocations.</p>
                <button onclick="go(0)">Open dataset observatory</button>
              </div>`;
        }

        if(page === 7){
            body += `<button class="primary" id="studio-action">Load audit history</button>`;
        }

        host.innerHTML =
            (cover ? cover.outerHTML : "") +
            panel(body + '<div id="studio-result" aria-live="polite"></div>') +
            panel('<small>RISK DISCLOSURE</small><p>Research and education only. Paper trading only. Not investment advice.</p>');

        const result = $("studio-result");

        function show(html){
            if(result.isConnected && page===selectedPage){
                result.innerHTML = html;
            }
        }

        async function status(){
            const r = await request("/api/studio/status");

            show(`
              <div class="competition-metrics">
                <div><strong>${r.documents.length}</strong><small>Documents</small></div>
                <div><strong>${r.passages}</strong><small>Passages</small></div>
                <div><strong>${r.feed_count}</strong><small>Feed items</small></div>
              </div>
              ${r.documents.map(d=>record(d)+
                '<small>SHA-256: '+esc(d.sha256)+'</small>').join("")}
              <p>Market schema validation is pending.</p>`);
        }

        async function analyse(){
            const r = await request(selectedPage===3?"/api/studio/ai-analyse":"/api/studio/analyse",{method:"POST"});

            show(`
              <small>REVISION ${r.revision} / ${esc(r.audit_id)}</small>
              <h2 class="studio-verdict">${esc(r.verdict)}</h2>
              <div class="competition-metrics">
                <div><strong>${r.feed_count}</strong><small>Feed items</small></div>
                <div><strong>${r.quarantined}</strong><small>Quarantined</small></div>
                <div><strong>${r.pending}</strong><small>Pending</small></div>
              </div>
              <div class="studio-agents">
                ${r.agents.map(a=>`
                  <article><h3>${esc(a.name)}</h3><p>${esc(a.finding)}</p></article>
                `).join("")}
              </div>
              ${r.findings.map(f=>`
                <article class="studio-record">
                  <small>${esc(f.id)}</small>
                  <h3>${esc(f.status)}</h3>
                  <p>${esc(f.flags.join(", ") || "Awaiting verification")}</p>
                </article>
              `).join("")}`);
        }

        async function execute(){
            const button = $("studio-action");
            if(button) button.disabled=true;

            show("<p>Investigating evidence. AI Tribunal may take up to a minute...</p>");

            try{
                if(selectedPage===0){
                    const r=await request("/api/studio/index",{method:"POST"});

                    if(!r.indexed){
                        show("<pre>"+esc(JSON.stringify(r.errors,null,2))+"</pre>");
                        return;
                    }

                    await status();
                }

                if(selectedPage===1){
                    const query=$("studio-input").value.trim();
                    if(!query) throw Error("Enter a search query.");

                    const r=await request("/api/studio/search",{
                        method:"POST",
                        headers:{"Content-Type":"application/json"},
                        body:JSON.stringify({query})
                    });

                    show(r.results.length ? r.results.map(e=>`
                      <article class="studio-record">
                        <small>${esc(e.id)}</small>
                        <h3>${esc(e.filename)}</h3>
                        <small>${esc(e.locator)}</small>
                        <blockquote>${esc(e.text)}</blockquote>
                        <small>Indexed, not independently verified</small>
                      </article>
                    `).join("") : "<p>No matching indexed passages.</p>");
                }

                if([2,3,5].includes(selectedPage)){
                    const text=$("studio-input").value.trim();

                    if(!text) throw Error("Enter a feed item.");

                    await request("/api/studio/feed",{
                        method:"POST",
                        headers:{"Content-Type":"application/json"},
                        body:JSON.stringify({text})
                    });

                    await analyse();
                }

                if(selectedPage===7){
                    const r=await request("/api/studio/audits");

                    show(r.length ? r.map(a=>`
                      <article class="studio-record">
                        <small>REVISION ${a.revision}</small>
                        <h3>${esc(a.verdict)}</h3>
                        <p>${esc(a.timestamp)}</p>
                        <small>${esc(a.audit_id)}</small>
                      </article>
                    `).join("") : "<p>No analysis revisions yet.</p>");
                }
            }catch(e){
                show("<p>"+esc(e.message)+"</p>");
            }finally{
                if(button) button.disabled=false;
            }
        }

        if($("studio-action")) $("studio-action").onclick=execute;

        if($("studio-rerun")){
            $("studio-rerun").onclick=()=>analyse().catch(e=>show(esc(e.message)));
        }

        if(page===0) status().catch(e=>show(esc(e.message)));
    };

    if(page>=0) render();
})();

