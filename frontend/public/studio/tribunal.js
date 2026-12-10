(function () {
    const previousContent = content;
    let sequence = 0;

    function safeSource(url) {
        try {
            const parsed = new URL(url);
            return parsed.protocol === "https:" && !parsed.username && !parsed.password
                ? esc(parsed.href) : "#";
        } catch {
            return "#";
        }
    }

    content = function () {
        previousContent();

        if (page !== 3) return;

        const host = $("content");
        const cover = host.querySelector(".studio-cover");
        const coverHTML = cover ? cover.outerHTML : "";

        host.innerHTML = coverHTML + `
          <section class="tribunal-room">
            <div class="tribunal-intro">
              <small>VERIDICT / ADVERSARIAL RESEARCH</small>
              <h2>The market<br>on trial.</h2>
              <p>Three analytical perspectives. One transparent verdict.</p>
              <button class="primary" id="tribunal-run">Begin investigation &#8599;</button>
            </div>
            <div id="tribunal-output" aria-live="polite">
              <p>Ready to investigate ${esc(names[company])}.</p>
            </div>
          </section>`;

        $("tribunal-run").onclick = runTribunal;
    };

    async function runTribunal() {
        const token = ++sequence;
        const selected = company;
        const output = $("tribunal-output");
        const button = $("tribunal-run");

        button.disabled = true;
        output.innerHTML = '<div class="tribunal-loading">Examining market evidence...</div>';

        try {
            const r = await request("/api/tribunal/" + encodeURIComponent(selected));

            if (token !== sequence || page !== 3 ||
                selected !== company || !output.isConnected) return;

            output.innerHTML = `
              <div class="tribunal-meta">
                <span>${esc(r.symbol)}</span>
                <span>${esc(r.as_of)}</span>
                <span>AUDIT / ${esc(r.audit_id)}</span>
              </div>

              <div class="tribunal-agents">
                ${r.agents.map((a,i)=>`
                  <article class="tribunal-agent agent-${i}">
                    <small>0${i+1} / ANALYTICAL AGENT</small>
                    <h2>${esc(a.name)}.</h2>
                    ${a.claims.length ? a.claims.map(c=>`
                      <p>${esc(c.text)}</p>
                      <small>${c.evidence.map(esc).join(" / ")}</small>
                    `).join("") : "<p>No supporting directional claim from available evidence.</p>"}
                  </article>
                `).join("")}
              </div>

              <div class="tribunal-judge">
                <small>04 / INDEPENDENT JUDGE</small>
                <h2>${esc(r.verdict)}</h2>
                <div class="tribunal-prob">${(r.probability*100).toFixed(2)}%</div>
                <p>Model probability of outperforming Nifty 50 over ${esc(r.horizon_sessions)} sessions.</p>
                <p>${esc(r.judge.reason)}</p>
                <p>${r.judge.contradiction ? "Contradictory directional signals detected." : "No opposing directional votes detected."}</p>
              </div>

              <section class="tribunal-evidence">
                <small>05 / CHAIN OF EVIDENCE</small>
                <h2>Inspect the record.</h2>
                ${r.evidence.map(e=>`
                  <article>
                    <small>${esc(e.id)}</small>
                    <div>
                      <h3>${esc(e.title)}</h3>
                      <p>${esc(e.method)}</p>
                      <a href="${safeSource(e.source)}" target="_blank" rel="noopener">Source &#8599;</a>
                      <a href="${safeSource(e.benchmark)}" target="_blank" rel="noopener">Benchmark &#8599;</a>
                    </div>
                    <strong>${esc(e.value)}${esc(e.unit)}</strong>
                  </article>
                `).join("")}
              </section>

              <section class="tribunal-survival">
                <small>06 / VERDICT SURVIVAL TEST</small>
                <h2>What survives?</h2>
                <div class="tribunal-prob">${(r.stability*100).toFixed(1)}%</div>
                <p>Share of evidence-removal experiments retaining the original verdict.</p>
                ${r.survival.map(e=>`
                  <article>
                    <div><small>REMOVE ${esc(e.removed)}</small><h3>${esc(e.title)}</h3></div>
                    <span>${esc(e.verdict)}</span>
                    <b class="${e.survived?"survived":"fractured"}">${e.survived?"SURVIVED":"CHANGED"}</b>
                  </article>
                `).join("")}
                <p>${esc(r.judge.warning)}</p>
              </section>

              <div class="panel">
                <small>RESEARCH LIMITATIONS</small>
                <p>${esc(r.mode)}. ${esc(r.judge.limitations)}</p>
                <p>Paper research only. Not investment advice.</p>
              </div>`;
        } catch(e) {
            if(output.isConnected)
                output.textContent = "Investigation unavailable: " + e.message;
        } finally {
            if(button.isConnected) button.disabled = false;
        }
    }
})();
