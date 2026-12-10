(function(){
    const previous=content;

    content=function(){
        previous();

        if(page!==7) return;

        const panel=document.querySelector(".history-v2");
        if(!panel) return;
        const auditHeading = Array.from(
            document.querySelectorAll("h2,h3")
        ).find(el =>
            el.textContent.trim().toLowerCase()
            === "research audit history"
        );

        if(auditHeading){
            const auditPanel = auditHeading.closest(".competition-panel");

            if(auditPanel && auditPanel !== panel){
                panel.insertAdjacentElement("afterend", auditPanel);
            }
        }


        const symbol=company.endsWith(".NS")
            ?company:company+".NS";

        const calendar=document.createElement("section");
        calendar.className="calendar-explorer";

        calendar.innerHTML=`
            <small>EXPLORE A SPECIFIC PERIOD</small>
            <h2>Travel through the market.</h2>
            <p>Choose when you want to explore.</p>

            <div class="calendar-tabs">
                <button data-mode="year">Year</button>
                <button data-mode="month">Month</button>
                <button data-mode="day">Specific date</button>
                <button data-mode="range" class="active">Custom range</button>
            </div>

            <div id="calendar-fields">
                Loading available dates...
            </div>

            <div class="calendar-actions">
                <button class="primary" id="calendar-apply">
                    Explore history
                </button>

                <button id="calendar-download">
                    Download CSV
                </button>
            </div>

            <div id="calendar-result"></div>
        `;

        const ranges=panel.querySelector(".history-ranges");

        if(ranges){
            ranges.insertAdjacentElement("afterend",calendar);
        }else{
            panel.prepend(calendar);
        }

        const oldYears=panel.querySelector("#history-years");
        if(oldYears) oldYears.style.display="none";

        let mode="range";
        let bounds=null;
        let revision=0;

        const months=[
            "January","February","March","April",
            "May","June","July","August",
            "September","October","November","December"
        ];

        const money=v=>new Intl.NumberFormat("en-IN",{
            style:"currency",
            currency:"INR",
            maximumFractionDigits:2
        }).format(v);

        const change=v=>v===null
            ?"Unavailable"
            :(v>0?"+":"")+Number(v).toFixed(2)+"%";

        function showFields(){
            if(!bounds) return;

            const fields=$("calendar-fields");

            const yearSelect=`
                <label>Select year
                    <select id="calendar-year">
                        ${[...bounds.years].reverse().map(y=>
                            `<option value="${esc(y)}">${esc(y)}</option>`
                        ).join("")}
                    </select>
                </label>
            `;

            if(mode==="year"){
                fields.innerHTML=yearSelect;
            }

            if(mode==="month"){
                fields.innerHTML=yearSelect+`
                    <label>Select month
                        <select id="calendar-month"></select>
                    </label>
                `;

                const updateMonths=()=>{
                    const y=$("calendar-year").value;

                    $("calendar-month").innerHTML=bounds.months
                        .filter(m=>m.startsWith(y+"-"))
                        .map(m=>`
                            <option value="${esc(m.slice(5))}">
                                ${esc(months[Number(m.slice(5))-1])}
                            </option>
                        `).join("");
                };

                $("calendar-year").onchange=updateMonths;
                updateMonths();
            }

            if(mode==="day"){
                fields.innerHTML=`
                    <label>Select date
                        <input type="date" id="calendar-day"
                            min="${esc(bounds.start)}"
                            max="${esc(bounds.end)}"
                            value="${esc(bounds.end)}">
                    </label>
                `;
            }

            if(mode==="range"){
                fields.innerHTML=`
                    <label>From
                        <input type="date" id="calendar-start"
                            min="${esc(bounds.start)}"
                            max="${esc(bounds.end)}"
                            value="${esc(bounds.start)}">
                    </label>

                    <label>To
                        <input type="date" id="calendar-end"
                            min="${esc(bounds.start)}"
                            max="${esc(bounds.end)}"
                            value="${esc(bounds.end)}">
                    </label>
                `;
            }
        }

        calendar.querySelectorAll("[data-mode]").forEach(btn=>{
            btn.onclick=()=>{
                revision++;
                mode=btn.dataset.mode;

                calendar.querySelectorAll("[data-mode]").forEach(
                    b=>b.classList.toggle("active",b===btn)
                );

                $("calendar-result").textContent="";
                showFields();
            };
        });

        $("calendar-download").onclick=()=>{
            panel.dispatchEvent(new CustomEvent("calendar-export"));
        };

        $("calendar-apply").onclick=async()=>{
            if(!bounds) return;

            const run=++revision;
            const out=$("calendar-result");

            out.textContent="";

            try{
                if(mode==="day"){
                    const date=$("calendar-day").value;

                    if(!date) throw Error("Choose a date.");

                    out.textContent="Loading market records...";

                    const r=await request(
                        "/api/calendar/day/"+encodeURIComponent(symbol)
                        +"?date="+encodeURIComponent(date)
                    );

                    if(run!==revision || !calendar.isConnected) return;

                    out.innerHTML=`
                        <article class="calendar-day-card">
                            <small>MARKET RECORD</small>
                            <h3>${esc(r.trading_date)}</h3>

                            ${r.previous_trading_day_used?`
                                <p>No trading record on ${esc(r.requested_date)}.
                                Showing the previous available trading day.</p>
                            `:""}

                            <div class="calendar-day-metrics">
                                <div>
                                    <small>Adjusted share price</small>
                                    <h2>${money(r.adjusted_share_price)}</h2>
                                    <p>Daily change: ${change(r.company_change_pct)}</p>
                                </div>

                                <div>
                                    <small>Nifty 50 index</small>
                                    <h2>${Number(r.market_index_value).toFixed(2)}</h2>
                                    <p>Daily change: ${change(r.market_change_pct)}</p>
                                </div>
                            </div>

                            <p>${esc(r.limitations)}</p>
                        </article>
                    `;

                    return;
                }

                let start,end;

                if(mode==="year"){
                    const year=$("calendar-year").value;
                    start=year+"-01-01";
                    end=year+"-12-31";
                }

                if(mode==="month"){
                    const year=$("calendar-year").value;
                    const month=$("calendar-month").value;

                    const last=new Date(
                        Number(year),Number(month),0
                    ).getDate();

                    start=year+"-"+month+"-01";
                    end=year+"-"+month+"-"+String(last).padStart(2,"0");
                }

                if(mode==="range"){
                    start=$("calendar-start").value;
                    end=$("calendar-end").value;
                }

                if(!start || !end){
                    throw Error("Select both dates.");
                }

                if(start>end){
                    throw Error("Start date must be before the end date.");
                }

                start=start<bounds.start?bounds.start:start;
                end=end>bounds.end?bounds.end:end;

                if(start>=end){
                    throw Error("Choose a longer range, or use Specific date.");
                }

                panel.dispatchEvent(
                    new CustomEvent("calendar-range",{
                        detail:{start,end}
                    })
                );

                out.textContent="Exploring "+start+" to "+end;

            }catch(e){
                if(run===revision && calendar.isConnected){
                    out.textContent=e.message;
                }
            }
        };

        request("/api/calendar/available/"+encodeURIComponent(symbol))
            .then(r=>{
                if(!calendar.isConnected) return;

                bounds=r;
                showFields();
            })
            .catch(e=>{
                if(calendar.isConnected){
                    $("calendar-fields").textContent=e.message;
                }
            });
    };

    if(page>=0) render();
})();
