(function(){
    const previous=content;

    content=function(){
        previous();

        if(page!==4) return;

        const host=$("content");
        if(!host) return;

        const symbol=company.endsWith(".NS")
            ?company:company+".NS";

        const panel=document.createElement("section");

        panel.className="competition-panel v15-panel";

        panel.innerHTML=`
            <small>VERIDICT / RESEARCH FOR EVERYONE</small>
            <h2>Understand the forecast.</h2>

            <div class="v15-actions">
                <select id="v15-language" aria-label="Explanation language">
                    <option value="en">English</option>
                    <option value="bn">Bengali</option>
                    <option value="hi">Hindi</option>
                </select>

                <button class="primary" id="v15-explain">
                    Explain
                </button>

                <button id="v15-speak">
                    Listen
                </button>

                <button id="v15-validation">
                    Model validation
                </button>
            </div>

            <div id="v15-output" aria-live="polite"></div>
            <div id="v15-report"></div>
        `;

        host.appendChild(panel);

        let explanation="";
        let spokenLanguage="en";

        async function explain(){
            const lang=$("v15-language").value;

            try{
                const r=await request(
                    "/api/accessibility-v15/explain/"
                    +encodeURIComponent(symbol)+"/"+lang
                );

                if(!panel.isConnected) return;

                explanation=r.explanation;
                spokenLanguage=lang;

                $("v15-output").lang=lang;
                $("v15-output").textContent=explanation;

            }catch(e){
                if(panel.isConnected){
                    $("v15-output").lang="en";
                    $("v15-output").textContent=e.message;
                }
            }
        }

        $("v15-explain").onclick=explain;
        $("v15-language").onchange=explain;

        $("v15-speak").onclick=async()=>{
            if(!explanation) await explain();

            if(!explanation || !window.speechSynthesis) return;

            speechSynthesis.cancel();

            const speech=new SpeechSynthesisUtterance(explanation);

            speech.lang={
                en:"en-IN",
                bn:"bn-IN",
                hi:"hi-IN"
            }[spokenLanguage];

            const voice=speechSynthesis.getVoices().find(
                v=>v.lang.toLowerCase().startsWith(spokenLanguage)
            );

            if(!voice){
                $("v15-output").textContent=
                    explanation+" — Matching voice may not be installed.";
            }else{
                speech.voice=voice;
            }

            speechSynthesis.speak(speech);
        };

        $("v15-validation").onclick=async()=>{
            const out=$("v15-report");

            try{
                const r=await request(
                    "/api/accessibility-v15/validation"
                );

                if(!panel.isConnected) return;

                out.innerHTML=`
                    <h3>Experimental forecasting validation</h3>

                    <div class="v15-grid">
                        <article>
                            <small>Companies</small>
                            <h2>${esc(r.companies)}</h2>
                        </article>

                        <article>
                            <small>Labeled examples</small>
                            <h2>${r.labeled_examples.toLocaleString()}</h2>
                        </article>

                        <article>
                            <small>Model Brier score</small>
                            <h2>${r.mean_brier.toFixed(4)}</h2>
                        </article>

                        <article>
                            <small>Baseline Brier score</small>
                            <h2>${r.baseline_brier.toFixed(4)}</h2>
                        </article>
                    </div>

                    <p>${r.beats_baseline
                        ?"Experimental model outperformed the constant baseline on average."
                        :"Experimental model did not outperform the constant baseline."
                    }</p>

                    <p>Lower Brier scores indicate better probability accuracy.</p>

                    <p>Production model unchanged.</p>

                    ${r.folds.map(f=>`
                        <article class="v15-fold">
                            <h3>Walk-forward fold ${esc(f.fold)}</h3>
                            <p>${esc(f.winner)}</p>
                            <p>Test Brier: ${f.test.brier.toFixed(4)}</p>
                            <p>Baseline: ${f.baseline.brier.toFixed(4)}</p>
                            <p>Accuracy: ${(100*f.test.accuracy).toFixed(1)}%</p>
                            <p>Test examples: ${esc(f.test_rows)}</p>
                        </article>
                    `).join("")}

                    <h3>Limitations</h3>

                    ${r.limitations.map(l=>`
                        <p>${esc(l)}</p>
                    `).join("")}
                `;

            }catch(e){
                out.textContent=e.message;
            }
        };

        explain();
    };

    if(page>=0) render();
})();
