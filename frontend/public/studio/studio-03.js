
(function () {
    const main = document.getElementById('main');
    if (!main) return;

    function mountLanding() {
        if (main.querySelector('.cinematic-landing')) return;

        if (!main.querySelector('.hero')) {
            document.body.classList.remove('cinematic-home');
            return;
        }

        document.body.classList.add('cinematic-home');

        main.innerHTML = `
        <section class="cinematic-landing">
            <img src="/images/veridict-landing.webp?v=final2026"
                 alt="VERIDICT Studio Edition financial research workspace">

            <button class="cinematic-hit cinematic-brand"
                    aria-label="Open VERIDICT directory"
                    onclick="toggle(true)"></button>

            <button class="cinematic-hit cinematic-menu"
                    aria-label="Explore directory"
                    onclick="toggle(true)"></button>

            <button class="cinematic-hit cinematic-enter"
                    aria-label="Enter the studio"
                    onclick="toggle(true)"></button>

            ${[
                [4.8,13.5],
                [19.5,10.7],
                [31.5,8],
                [41.5,8.5],
                [51.5,14.5],
                [67.5,8.5],
                [77.5,8],
                [87,11]
            ].map(([left,width],i)=>`
                <button
                    class="cinematic-hit cinematic-module"
                    style="left:${left}%;width:${width}%"
                    aria-label="${modules[i][1]}"
                    onclick="go(${i})">
                </button>
            `).join('')}
        </section>
        <div class="studio-about">
          <section class="about-intro"><div><small>01 / THE PURPOSE</small><h2>Markets tell stories.<br><em>Evidence matters.</em></h2></div><div><p>VERIDICT is an independent financial research workspace for investigating Indian equities. Explore market data, examine sources, challenge competing interpretations and understand uncertainty before forming a view.</p><button class="primary" onclick="go(0)">Begin an investigation ↗</button></div></section>
          <section class="about-stats">${[['20','Companies'],['05','Sectors'],['08','Research instruments'],['01','Evidence-first philosophy']].map(([n,t])=>`<div><b>${n}</b><small>${t}</small></div>`).join('')}</section>
          <section class="about-method"><div><small>02 / THE METHOD</small><h2>From question<br>to conviction.</h2></div><div>${[['Investigate','Examine historical prices and market context.'],['Challenge','Compare opposing research perspectives.'],['Verify','Inspect provenance and suspicious claims.'],['Evaluate','Explore probabilities and hypothetical risks.']].map(([t,d],i)=>`<article><small>0${i+1}</small><div><h3>${t}</h3><p>${d}</p></div></article>`).join('')}</div></section>
          <section class="about-index"><small>03 / THE INSTRUMENTS</small><h2>Choose your line of inquiry.</h2>${modules.map((m,i)=>`<button onclick="go(${i})"><small>0${i+1}</small><b>${m[1]}</b><span>${m[2]}</span><strong>↗</strong></button>`).join('')}</section>
          <section class="about-end"><small>04 / THE MANIFESTO</small><h2>Question everything.<br><em>Believe what survives.</em></h2><button class="primary" onclick="toggle(true)">Enter the studio ↗</button><p>Paper research and education only. Not investment advice. Forecasts are uncertain; some instruments are illustrative prototypes.</p></section>
        </div>`;
    }

    mountLanding();

    new MutationObserver(mountLanding).observe(main,{
        childList:true,
        subtree:true
    });
})();



