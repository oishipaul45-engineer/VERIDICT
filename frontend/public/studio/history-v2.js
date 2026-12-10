(function(){
    const previous=content;

    content=function(){
        previous();

        if(page!==7) return;

        const host=$("content");
        if(!host) return;

        const symbol=company.endsWith(".NS")
            ? company : company+".NS";

        
        const oldTimeline = host.querySelector(".timeline");

        if(oldTimeline){
            const label = oldTimeline.previousElementSibling;
            if(label && label.tagName==="SMALL") label.remove();
            oldTimeline.remove();
        }

        const oldDate = host.querySelector("#date");
        if(oldDate) oldDate.closest(".panel")?.remove();

        const oldReplay=$("q-run");


        if(oldReplay){
            oldReplay.closest(".competition-panel")?.remove();
        }

        const panel=document.createElement("section");
        panel.className="competition-panel history-v2";

        panel.innerHTML=`
            <small>VERIDICT / TIME MACHINE 2.0</small>
            <h2>Explore the past.</h2>
            <p>See how ${esc(symbol.replace(".NS",""))} performed compared with the overall market.</p>

            <div class="history-ranges">
                ${["1M","6M","1Y","3Y","5Y","10Y"].map(p=>`
                    <button data-period="${p}"
                        class="${p==="10Y"?"active":""}" aria-pressed="${p==="10Y"}">
                        ${p}
                    </button>
                `).join("")}
            </div>

            
            <div id="history-years" class="history-ranges"></div>
            <div id="history-dates"></div>


            <div class="history-legend">
                <span><i class="company-dot"></i>Selected company</span>
                <span><i class="market-dot"></i>Overall market (Nifty 50)</span>
            </div>

            <p id="history-status" class="sr-only" role="status"></p>
            <div id="history-chart"></div>

            <div id="history-hover"></div>

            <div class="history-investment">
                <h3>What if you had invested?</h3>
                <label for="history-amount">Starting amount (INR)</label>
                <input id="history-amount" type="number"
                    min="1" max="100000000" value="10000">
                <button class="primary" id="history-calculate">
                    Calculate
                </button>
            </div>

            <div id="history-summary"></div>
        `;

        host.appendChild(panel);

        
        let selectedYear=null;
        let availableYears=[];
        let period="10Y";
        let calendarQuery="";


        let data=null;
        let generation=0;

        const money=v=>new Intl.NumberFormat("en-IN",{
            style:"currency",
            currency:"INR",
            maximumFractionDigits:2
        }).format(v);

        const percent=v=>
            (v>0?"+":"")+Number(v).toFixed(2)+"%";

        const readable=d=>new Date(
            d+"T00:00:00"
        ).toLocaleDateString("en-IN",{
            day:"numeric",
            month:"short",
            year:"numeric"
        });

        function drawChart(){
            const observations=data.observations;

            const W=900,H=340;
            const L=55,R=20,T=20,B=42;

            const values=observations.flatMap(
                o=>[o.company,o.market]
            );

            let low=Math.min(...values);
            let high=Math.max(...values);

            const spread=Math.max(1,high-low);
            low-=spread*.06;
            high+=spread*.06;

            const x=i=>L+i/Math.max(1,observations.length-1)*(W-L-R);
            const y=v=>T+(high-v)/(high-low)*(H-T-B);

            const line=key=>observations.map(
                (o,i)=>`${i?"L":"M"}${x(i).toFixed(2)},${y(o[key]).toFixed(2)}`
            ).join(" ");

            const ticks=Array.from({length:5},(_,i)=>
                low+(high-low)*i/4
            );

            const dateTicks=Array.from({length:5},(_,i)=>
                Math.round(i*(observations.length-1)/4)
            );

            $("history-chart").innerHTML=`
                <svg id="history-svg" viewBox="0 0 ${W} ${H}"
                    role="img"
                    aria-label="Historical company and market comparison">

                    ${ticks.map(v=>`
                        <line x1="${L}" y1="${y(v)}"
                            x2="${W-R}" y2="${y(v)}"
                            stroke="#30383e" stroke-dasharray="4 5"/>
                        <text x="${L-8}" y="${y(v)+4}"
                            text-anchor="end" fill="#a8afb6"
                            font-size="11">${Math.round(v)}</text>
                    `).join("")}

                    ${dateTicks.map(i=>`
                        <text x="${x(i)}" y="${H-10}"
                            text-anchor="middle"
                            fill="#a8afb6" font-size="11">
                            ${observations[i].date.slice(0,7)}
                        </text>
                    `).join("")}

                    <path d="${line("market")}"
                        fill="none" stroke="#8495AA"
                        stroke-width="2.5"/>

                    <path d="${line("company")}"
                        fill="none" stroke="#D9F44C"
                        stroke-width="2.5"/>

                    <g id="history-crosshair" visibility="hidden">
                        <line id="history-cursor"
                            y1="${T}" y2="${H-B}"
                            stroke="#f4f0e7"
                            stroke-dasharray="4 4"/>
                        <circle id="history-company-point"
                            r="5" fill="#D9F44C"/>
                        <circle id="history-market-point"
                            r="5" fill="#8495AA"/>
                    </g>
                </svg>
                <details class="history-data">
                    <summary>Explore historical values with keyboard or table</summary>
                    <label for="history-observation">Historical observation</label>
                    <input id="history-observation" type="range" min="0"
                        max="${observations.length-1}" value="0" step="1"
                        aria-describedby="history-hover">
                    <table>
                        <caption>Historical investment comparison in Indian rupees</caption>
                        <thead><tr><th scope="col">Date</th><th scope="col">Company value</th><th scope="col">Nifty 50 value</th><th scope="col">Adjusted share price</th></tr></thead>
                        <tbody>${observations.map(o=>`<tr><th scope="row">${esc(readable(o.date))}</th><td>${esc(money(o.company_value))}</td><td>${esc(money(o.market_value))}</td><td>${esc(money(o.adjusted_price))}</td></tr>`).join("")}</tbody>
                    </table>
                </details>
            `;

            const svg=$("history-svg");
            const slider=$("history-observation");

            function showObservation(i){
                const o=observations[i];
                slider.value=String(i);
                slider.setAttribute("aria-valuetext", `${readable(o.date)}; company ${money(o.company_value)}; Nifty 50 ${money(o.market_value)}; adjusted share price ${money(o.adjusted_price)}`);

                $("history-crosshair").setAttribute(
                    "visibility","visible"
                );

                $("history-cursor").setAttribute("x1",x(i));
                $("history-cursor").setAttribute("x2",x(i));

                $("history-company-point").setAttribute("cx",x(i));
                $("history-company-point").setAttribute("cy",y(o.company));

                $("history-market-point").setAttribute("cx",x(i));
                $("history-market-point").setAttribute("cy",y(o.market));

                $("history-hover").innerHTML=`
                    <strong>${readable(o.date)}</strong>
                    <span>Company: ${money(o.company_value)}</span>
                    <span>Market: ${money(o.market_value)}</span>
                    <span>Adjusted share price: ${money(o.adjusted_price)}</span>
                `;
            }
            slider.addEventListener("input",()=>showObservation(Number(slider.value)));
            showObservation(0);

            svg.addEventListener("pointermove",e=>{
                const point=svg.createSVGPoint();
                point.x=e.clientX;
                point.y=e.clientY;
                const local=point.matrixTransform(svg.getScreenCTM().inverse());
                const i=Math.max(0,Math.min(observations.length-1,
                    Math.round((local.x-L)/(W-L-R)*(observations.length-1))));
                showObservation(i);
            });

            svg.addEventListener("pointerleave",()=>{
                $("history-crosshair").setAttribute(
                    "visibility","hidden"
                );
            });
        }

        async function loadHistory(){
            const run=++generation;

            const amount=Number(
                $("history-amount").value
            );

            if(!Number.isFinite(amount)||amount<1||amount>100000000){
                $("history-summary").textContent=
                    "Enter a valid investment amount.";
                $("history-amount").setAttribute("aria-invalid", "true");
                $("history-amount").setAttribute("aria-describedby", "history-summary");
                return;
            }

            $("history-amount").removeAttribute("aria-invalid");
            $("history-amount").removeAttribute("aria-describedby");
            $("history-chart").setAttribute("aria-busy", "true");
            $("history-status").textContent="Loading historical market data.";

            $("history-chart").textContent=
                "Loading historical market data...";

            $("history-summary").textContent="";
            $("history-hover").textContent="";

            try{
                const result=await request(
                    "/api/history/"+encodeURIComponent(symbol)
                    +"?period="+period
                    +"&investment="+amount+calendarQuery+(selectedYear?"&year="+selectedYear:"")
                );

                if(run!==generation || !panel.isConnected) return;

                
                if(period==="10Y" && !selectedYear){
                    availableYears=Array.from(new Set(
                        result.observations.map(o=>o.date.slice(0,4))
                    ));

                    $("history-years").innerHTML=availableYears.map(year=>
                        `<button data-year="${year}" aria-pressed="false">${year}</button>`
                    ).join("");

                    $("history-years").querySelectorAll("button").forEach(btn=>{
                        btn.onclick=()=>{
                            selectedYear=btn.dataset.year;
                            period="10Y";

                            panel.querySelectorAll("[data-period]").forEach(b=>{
                                b.classList.remove("active");
                                b.setAttribute("aria-pressed", "false");
                            });

                            $("history-years").querySelectorAll("button").forEach(b=>{
                                b.classList.toggle("active",b===btn);
                                b.setAttribute("aria-pressed", String(b===btn));
                            });

                            loadHistory();
                        };
                    });
                }

                data=result;


                $("history-dates").textContent=
                    readable(data.start)+" - "+
                    readable(data.end)+" | "+
                    data.sessions+" trading days";

                drawChart();
                $("history-chart").setAttribute("aria-busy", "false");
                $("history-status").textContent=`Historical data loaded: ${data.sessions} trading days.`;

                const decline=data.largest_decline;

                $("history-summary").innerHTML=`
                    <div class="history-metrics">
                        <article>
                            <small>YOUR COMPANY INVESTMENT</small>
                            <h2>${money(data.company_value)}</h2>
                            <p>${percent(data.company_return_pct)}</p>
                        </article>

                        <article>
                            <small>MARKET COMPARISON</small>
                            <h2>${money(data.market_value)}</h2>
                            <p>${percent(data.market_return_pct)}</p>
                        </article>

                        <article>
                            <small>HIGHEST ADJUSTED SHARE PRICE</small>
                            <h2>${money(data.highest_adjusted_price)}</h2>
                            <p>${readable(data.highest_date)}</p>
                        </article>

                        <article>
                            <small>LOWEST ADJUSTED SHARE PRICE</small>
                            <h2>${money(data.lowest_adjusted_price)}</h2>
                            <p>${readable(data.lowest_date)}</p>
                        </article>
                    </div>

                    <article class="studio-record">
                        <h3>Biggest fall and recovery</h3>
                        <h2>${percent(decline.pct)}</h2>
                        <p>Previous high: ${readable(decline.peak_date)}</p>
                        <p>Lowest point: ${readable(decline.lowest_date)}</p>
                        <p>Recovered: ${
                            decline.recovery_date
                            ?readable(decline.recovery_date)
                            :"Not recovered within this period"
                        }</p>
                    </article>

                    <small>Data: ${esc(data.sources.provider)}</small>
                    <p>${esc(data.sources.company)} / ${esc(data.sources.market)}</p>
                    <p>${esc(data.limitations)}</p>
                    <p>Past performance does not guarantee future returns.</p>
                `;

            }catch(e){
                if(run!==generation || !panel.isConnected) return;
                $("history-chart").setAttribute("aria-busy", "false");
                $("history-status").textContent="Historical data unavailable: "+e.message;
                $("history-chart").textContent=e.message;
            }
        }

        panel.querySelectorAll("[data-period]").forEach(btn=>{
            btn.onclick=()=>{
                selectedYear=null;
                $("history-years").querySelectorAll("button").forEach(b=>{
                    b.classList.remove("active");
                    b.setAttribute("aria-pressed", "false");
                });
                calendarQuery="";
                period=btn.dataset.period;

                panel.querySelectorAll("[data-period]").forEach(b=>{
                    b.classList.toggle("active",b===btn);
                    b.setAttribute("aria-pressed", String(b===btn));
                });

                loadHistory();
            };
        });

        $("history-calculate").onclick=loadHistory;
        panel.addEventListener("calendar-range",e=>{
            period="10Y";
            if(typeof selectedYear!=="undefined") selectedYear=null;

            calendarQuery="&start_date="+encodeURIComponent(e.detail.start)
                +"&end_date="+encodeURIComponent(e.detail.end);

            panel.querySelectorAll("[data-period],[data-year]").forEach(b=>{
                b.classList.remove("active");
                b.setAttribute("aria-pressed", "false");
            });

            loadHistory();
        });

        panel.addEventListener("calendar-export",()=>{
            if(!data || !data.observations) return;

            const rows=[
                ["Date","Company index","Market index","Adjusted share price","Company investment value","Market investment value"],
                ...data.observations.map(o=>[
                    o.date,o.company,o.market,o.adjusted_price,
                    o.company_value,o.market_value
                ])
            ];

            const blob=new Blob(
                [rows.map(r=>r.join(",")).join("\\n").replaceAll("\\n","\n")],
                {type:"text/csv;charset=utf-8"}
            );

            const url=URL.createObjectURL(blob);
            const a=document.createElement("a");

            a.href=url;
            a.download=symbol+"-"+data.start+"-"+data.end+".csv";
            a.click();

            setTimeout(()=>URL.revokeObjectURL(url),1000);
        });


        loadHistory();
    };

    if(page>=0) render();
})();
