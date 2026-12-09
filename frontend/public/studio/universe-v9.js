
(function(){
    const expanded = {"Automobile": ["APOLLOTYRE", "ASHOKLEY", "BAJAJ-AUTO", "BALKRISIND", "BOSCHLTD", "EICHERMOT", "EXIDEIND", "HEROMOTOCO", "HYUNDAI", "M&M", "MARUTI", "MOTHERSON", "MRF", "TVSMOTOR"], "Banking": ["AXISBANK", "BANDHANBNK", "BANKBARODA", "BANKINDIA", "CANBK", "CENTRALBK", "FEDERALBNK", "HDFCBANK", "ICICIBANK", "IDFCFIRSTB", "INDIANB", "INDUSINDBK", "IOB", "KARURVYSYA", "KOTAKBANK", "MAHABANK", "PNB", "PSB", "RBLBANK", "SBIN", "SOUTHBANK", "UCOBANK", "UNIONBANK", "YESBANK"], "Consumer": ["BRITANNIA", "COLPAL", "DABUR", "EMAMILTD", "GODREJCP", "HINDUNILVR", "ITC", "MARICO", "NESTLEIND", "RADICO", "TATACONSUM", "VBL"], "Consumer durables": ["AMBER", "BLUESTARCO", "CROMPTON", "DIXON", "HAVELLS", "KAJARIACER", "TITAN", "VGUARD", "VOLTAS", "WHIRLPOOL"], "Energy": ["ADANIPOWER", "BPCL", "GAIL", "HINDPETRO", "IOC", "JSWENERGY", "NHPC", "NTPC", "ONGC", "POWERGRID", "RELIANCE", "TATAPOWER"], "Financial services": ["BAJAJFINSV", "BAJFINANCE", "CHOLAFIN", "HDFCAMC", "HDFCLIFE", "JIOFIN", "LICHSGFIN", "LICI", "MANAPPURAM", "MUTHOOTFIN", "PFC", "RECLTD", "SBILIFE", "SHRIRAMFIN"], "Healthcare": ["ALKEM", "APOLLOHOSP", "AUROPHARMA", "BIOCON", "CIPLA", "DIVISLAB", "DRREDDY", "FORTIS", "GLENMARK", "LAURUSLABS", "LUPIN", "MAXHEALTH", "SUNPHARMA", "TORNTPHARM", "ZYDUSLIFE"], "Infrastructure": ["ADANIPORTS", "GRINFRA", "IRB", "IRCON", "KEC", "KPIL", "LT", "NBCC", "NCC", "RITES", "RVNL"], "Metals and mining": ["COALINDIA", "HINDALCO", "HINDZINC", "JINDALSTEL", "JSWSTEEL", "MOIL", "NATIONALUM", "NMDC", "RATNAMANI", "SAIL", "TATASTEEL", "VEDL"], "Real estate": ["ANANTRAJ", "BRIGADE", "DLF", "GODREJPROP", "LODHA", "OBEROIRLTY", "PHOENIXLTD", "PRESTIGE", "SOBHA", "SUNTECK"], "Technology": ["BSOFT", "COFORGE", "HCLTECH", "INFY", "KPITTECH", "LTTS", "MPHASIS", "OFSS", "PERSISTENT", "SONATSOFTW", "TATAELXSI", "TCS", "TECHM", "WIPRO"], "Telecommunications": ["BHARTIARTL", "IDEA", "INDUSTOWER", "RAILTEL"]};
    const bankNames = {"HDFCBANK": "HDFC Bank", "ICICIBANK": "ICICI Bank", "SBIN": "State Bank of India", "AXISBANK": "Axis Bank", "KOTAKBANK": "Kotak Mahindra Bank", "INDUSINDBK": "IndusInd Bank", "FEDERALBNK": "Federal Bank", "IDFCFIRSTB": "IDFC FIRST Bank", "YESBANK": "Yes Bank", "BANDHANBNK": "Bandhan Bank", "RBLBANK": "RBL Bank", "KARURVYSYA": "Karur Vysya Bank", "SOUTHBANK": "South Indian Bank", "BANKBARODA": "Bank of Baroda", "PNB": "Punjab National Bank", "CANBK": "Canara Bank", "UNIONBANK": "Union Bank of India", "INDIANB": "Indian Bank", "BANKINDIA": "Bank of India", "CENTRALBK": "Central Bank of India", "UCOBANK": "UCO Bank", "IOB": "Indian Overseas Bank", "MAHABANK": "Bank of Maharashtra", "PSB": "Punjab and Sind Bank"};

    Object.keys(groups).forEach(k=>delete groups[k]);
    Object.assign(groups, expanded);

    Object.assign(names, bankNames);

    Object.values(expanded).flat().forEach(s=>{
        if(!names[s]) names[s]=s;
    });

    sector="Banking";

    if(!expanded.Banking.includes(company)){
        company="HDFCBANK";
    }

    function enhance(){
        document.querySelectorAll("select").forEach(select=>{
            if(select.dataset.v9Search) return;

            const options=Array.from(select.options);

            const matches=options.filter(o=>
                Object.values(expanded).flat().includes(o.value)
            );

            if(matches.length<2) return;

            select.dataset.v9Search="true";

            const input=document.createElement("input");

            input.type="search";
            input.placeholder="Search company...";
            input.className="company-search-v9";
            input.setAttribute("aria-label","Search company");

            select.insertAdjacentElement("beforebegin",input);

            input.addEventListener("input",()=>{
                const query=input.value.toLowerCase();

                Array.from(select.options).forEach(o=>{
                    o.hidden=!(
                        o.textContent.toLowerCase().includes(query)
                        || o.value.toLowerCase().includes(query)
                    );
                });
            });
        });
    }

    const observer=new MutationObserver(enhance);

    observer.observe(document.body,{
        childList:true,
        subtree:true
    });

    if(typeof sync==="function") sync();
    if(page>=0) render();

    enhance();
})();
