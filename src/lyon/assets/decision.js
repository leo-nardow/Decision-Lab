(function () {
  "use strict";
  const byId = id => document.getElementById(id);
  const escape = value => String(value == null ? "Non renseigné" : value).replace(/[&<>"']/g,
    c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const number = (value, digits=0) => value == null ? "Non chiffré" :
    new Intl.NumberFormat("fr-FR", {maximumFractionDigits:digits}).format(value);
  const euro = value => number(value) + " € HT";
  function fail(error) {
    const box = byId("fatal-error");
    box.hidden = false;
    box.textContent = "L'interface n'a pas pu afficher les résultats : " + error.message +
      ". Les exports Python restent disponibles dans data\\processed\\lyon_decision.";
  }
  window.addEventListener("error", event => { if (event.error) fail(event.error); });
  try {
    const data = JSON.parse(byId("decision-data").textContent);
    const scenarios = new Map(data.scenarios.map(s => [s.key, s]));
    const candidates = new Map(data.candidates.map(c => [c.id, c]));
    const maps = {}, layers = {};
    const state = {view:"synthese", budget:210000, cost:"central", equity:0, mode:"all", sector:"all", metric:"index"};
    const current = () => {
      const scenario = scenarios.get(`${state.cost}:${state.equity}:${state.budget}`);
      if (!scenario) throw new Error("Scénario absent des sorties du pipeline");
      return scenario;
    };
    function stat(label, value, note) {
      return `<div class="stat"><span>${escape(label)}</span><strong>${value}</strong><small>${escape(note)}</small></div>`;
    }
    function table(headers, rows) {
      return "<table><thead><tr>" + headers.map(h=>`<th>${escape(h)}</th>`).join("") +
        "</tr></thead><tbody>" + rows.map(row=>"<tr>"+row.map(c=>`<td>${escape(c)}</td>`).join("")+"</tr>").join("") +
        "</tbody></table>";
    }
    function map(id) {
      if (maps[id]) return maps[id];
      if (typeof L === "undefined") throw new Error("Bibliothèque cartographique locale manquante");
      const m = L.map(id, {preferCanvas:true, scrollWheelZoom:false});
      const boundary = L.geoJSON(data.boundary, {style:{color:"#35545e",weight:1.6,fill:false}}).addTo(m);
      m.fitBounds(boundary.getBounds(), {padding:[20,20]});
      L.control.scale({imperial:false}).addTo(m);
      m.attributionControl.addAttribution('Données © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · ODbL');
      const local = L.layerGroup(), plan = L.tileLayer.wms("https://data.geopf.fr/wms-r/wms", {
        layers:"GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2",styles:"normal",version:"1.3.0",format:"image/png",
        transparent:false,maxZoom:19,updateWhenIdle:true,keepBuffer:1,
        attribution:'© <a href="https://www.ign.fr/">IGN</a> · <a href="https://cartes.gouv.fr/cgu/">Géoplateforme</a> · Licence Ouverte'
      });
      const status = L.control({position:"bottomleft"});
      let statusBox, timer, errors=0, loaded=0;
      status.onAdd = () => { statusBox=L.DomUtil.create("div","tile-status"); statusBox.textContent="Chargement du fond IGN…"; return statusBox; };
      status.addTo(m);
      function fallback() {
        if (m.hasLayer(plan)) m.removeLayer(plan);
        if (!m.hasLayer(local)) local.addTo(m);
        statusBox.textContent="Vue locale · fond externe indisponible. Données et interactions conservées.";
        statusBox.dataset.state="offline";
        clearTimeout(timer);
      }
      plan.on("tileerror",()=>{ errors++; if(errors>=2 && !loaded) fallback(); });
      plan.on("tileload",()=>{
        loaded++; clearTimeout(timer); statusBox.textContent="Fond IGN · calculs et données locaux";
        statusBox.dataset.state="online";
      });
      m.on("baselayerchange",e=>{
        if(e.layer===local){clearTimeout(timer);statusBox.textContent="Vue locale · sans tuiles externes";statusBox.dataset.state="offline";}
        else{loaded=0;errors=0;timer=setTimeout(()=>{if(!loaded) fallback();},12000);}
      });
      L.control.layers({"IGN · Plan clair":plan,"Vue locale · sans tuiles":local},null,{collapsed:true}).addTo(m);
      timer=setTimeout(()=>{if(!loaded) fallback();},12000);
      plan.addTo(m);
      maps[id]=m; layers[id]=L.layerGroup().addTo(m);
      return m;
    }
    function marker(point, selected) {
      const content = selected ?
        `<h3>${selected.rank}. ${escape(point.name)}</h3><b>+${number(selected.marginal_population,1)} habitants nouvellement couverts par Citiz</b><br>` +
        `Dépenses / site sur 3 ans : ${euro(selected.cost_eur)} (hors frais communs)<br>Gain cumulé : ${number(selected.cumulative_population,1)} habitants<br>` +
        `Déjà couverts par Citiz dans la zone : ${number(point.already_covered_population,1)} habitants<br>` +
        `Modes au carreau d'origine : ${number(point.modes_at_origin)}<br>` +
        `Coordonnées : ${point.latitude.toFixed(6)}, ${point.longitude.toFixed(6)}<br>` +
        `<div class="note">${escape(point.status)}. ${escape(point.limitation)}.<br>${escape(selected.reason)}. Potentiel de couverture, pas demande prédite.</div>` :
        `<h3>${escape(point.name)}</h3>${escape(data.labels[point.mode])}<br>` +
        `${point.temporal_status==="historical"?"Archive 2022, pas l'offre actuelle":"Lieu référencé, disponibilité non garantie"}`;
      const item = selected ? L.marker([point.latitude,point.longitude], {
        icon:L.divIcon({className:"site-pin",html:String(selected.rank),iconSize:[32,32],iconAnchor:[16,16]})
      }) : L.circleMarker([point.latitude,point.longitude], {
        radius:point.mode==="citiz"?4:2.5,color:"#fff",weight:1,
        fillColor:data.colors[point.mode]||"#84979e",fillOpacity:.9
      });
      item.bindTooltip(selected ? `${selected.rank}. ${escape(point.name)}` : escape(point.name));
      item.bindPopup(content, {maxHeight:280});
      return item;
    }
    function drawPlan(id, method) {
      map(id); const layer=layers[id]; layer.clearLayers();
      const summary=id==="summary-map", scenario=current();
      const plan=method==="before"?null:scenario[method];
      const gained = new Set(plan ? plan.covered_cells : []);
      const currentCells = data.cells.features.filter(f=>f.properties.boundary_class==="inclus");
      L.geoJSON({type:"FeatureCollection",features:currentCells}, {
        style:f=>({fillColor:gained.has(f.properties.idcar_200m)?"#3bbba0":"#e3ebe7",
          fillOpacity:gained.has(f.properties.idcar_200m)?.52:.22,color:"#c3d4ce",weight:.45}),
        onEachFeature:(f,l)=>{
          const p=f.properties;
          l.bindPopup(`<h3>Carreau INSEE · ${escape(p.sector)}</h3>${number(p.population,1)} habitants du carreau entier<br>` +
            (p.routing_status!=="ok"?"Origine non raccordée : couverture inconnue":
              gained.has(p.idcar_200m)?"Nouvellement couvert par Citiz dans ce plan":
              p.citiz_covered?"Déjà couvert par une station Citiz référencée":"Non couvert par Citiz dans ce plan")+
            '<div class="note">Couverture du centroïde, pas de tous les domiciles.</div>');
        }
      }).addTo(layer);
      const showExisting=summary||byId("show-existing").checked, complement=!summary&&byId("show-complement").checked;
      data.places.filter(p=>(showExisting&&p.mode==="citiz") ||
        (complement&&["velov","scooter_parking"].includes(p.mode))).forEach(p=>marker(p).addTo(layer));
      if(plan) plan.selected.forEach(selection=>{
        const candidate=candidates.get(selection.id);
        if ((summary||byId("show-routes").checked) && data.catchments[selection.id])
          L.geoJSON(data.catchments[selection.id],{style:{color:"#087e80",weight:2,opacity:.65}}).addTo(layer);
        marker(candidate,selection).addTo(layer);
      });
    }
    function bar(label, value, max, reference=false) {
      return `<div class="bar-block"><div class="bar-header"><span>${escape(label)}</span><b>${number(value,1)} hab.</b></div>`+
        `<div class="bar-track"><div class="bar-fill${reference?" reference":""}" style="width:${max?100*value/max:0}%"></div></div></div>`;
    }
    function updateScenario() {
      const s=current(), o=s.optimized, r=s.reference, d=data.diagnostic;
      byId("budget-value").textContent=euro(state.budget);
      byId("problem-value").textContent=number(d.citiz_uncovered_population);
      byId("problem-context").textContent=`Sur ${number(d.routed_population)} habitants calculables · commune de Lyon uniquement.`;
      byId("solution-value").textContent=number(o.selected.length)+" sites";
      byId("impact-value").textContent="+"+number(o.population,1);
      byId("impact-context").textContent=`Enveloppe : ${euro(state.budget)} · coût mobilisé : ${euro(o.spent_eur)} sur trois ans.`;
      const kpis = [
        ["Indice d'accessibilité",number(d.median_cell_index,4),"option / habitant · médiane des carreaux calculables",""],
        ["Nouvellement desservis par Citiz","+"+number(o.population,1),"Habitants uniques · pas nouveaux usagers prévus","positive"],
        ["Coût par nouvel habitant",o.cost_per_person==null?"Non calculable":number(o.cost_per_person,2)+" € HT","Enveloppe publique · 3 ans · frais communs inclus",""],
        ["CO₂ potentiellement évité","Non chiffré","3 scénarios conditionnels · facteurs et report modal manquants","missing"],
        ["Investissement vers les zones prioritaires",o.equity_investment_share==null?"Sans investissement":number(100*o.equity_investment_share,1)+" %","Zone du site : au plus 1 mode récent accessible",""],
        ["Gain face à la référence",(s.gain_population>0?"+":"")+number(s.gain_population,1)+" hab.",
          s.gain_percent==null?"Référence sans couverture":`${number(s.gain_percent,1)} % · même budget et mêmes contraintes`,s.gain_population<0?"negative":"positive"]
      ];
      byId("decision-kpis").innerHTML=kpis.map((k,i)=>`<article class="kpi ${k[3]==="missing"?"missing":""}"><span class="kpi-number">0${i+1}</span><span class="kpi-label">${k[0]}</span><strong class="${k[3]}">${k[1]}</strong><small>${k[2]}</small></article>`).join("");
      const max=Math.max(o.population,r.population,1);
      byId("comparison-bars").innerHTML=bar("Sélection optimisée",o.population,max)+bar("Classement de référence",r.population,max,true);
      byId("comparison-callout").innerHTML=`<b>${s.gain_percent==null?"Comparaison non définie":(s.gain_percent>0?"+":"")+number(s.gain_percent,1)+" %"}</b>`+
        `${number(Math.abs(s.gain_population),1)} habitants ${s.gain_population<0?"de moins":"de plus"} couverts par Citiz à enveloppe identique.`;
      byId("equity-tradeoff").textContent=`Compromis d'équité : ${number(100*(o.equity_investment_share||0))} % du coût investi dans les zones prioritaires, contre ${number(100*(r.equity_investment_share||0))} % pour la référence. Le sélecteur « Équité » permet de tester un autre objectif.`;
      byId("optimization-stats").innerHTML=stat("Sites sélectionnés",number(o.selected.length),"sur "+number(data.candidates.length)+" candidats théoriques")+
        stat("Couverture Citiz supplémentaire","+"+number(o.population,1),"sans double compte")+
        stat("Coût mobilisé sur 3 ans",euro(o.spent_eur),"reste "+euro(o.unspent_eur))+
        stat("Offre Citiz améliorée",number(o.already_citiz_covered_improved_population,1),"habitants déjà couverts · hors gain principal");
      updateSiteList(); drawPlan("summary-map","optimized");
      if(maps["optimization-map"]) drawPlan("optimization-map",byId("plan-method").value);
      updateAdvanced();
    }
    function updateSiteList() {
      const method=byId("plan-method").value, plan=method==="before"?null:current()[method];
      if(!plan||!plan.selected.length){
        byId("site-list").innerHTML='<div class="empty-state">'+(method==="before"?"Situation initiale : aucun projet affiché.":"Ce budget ne finance aucun site avec les coûts retenus. Aucun impact n'est inventé.")+'</div>';return;
      }
      byId("site-list").innerHTML=plan.selected.map(s=>{
        const c=candidates.get(s.id);
        return `<button class="site-card" data-site="${escape(s.id)}"><span class="site-rank">${s.rank}</span><div><h3>${escape(c.name)}</h3>`+
          `<small>${escape(c.sector)} · ${c.latitude.toFixed(5)}, ${c.longitude.toFixed(5)} · point théorique</small><div class="site-metrics">`+
          `<div><b>+${number(s.marginal_population,1)}</b><span>HABITANTS · GAIN MARGINAL</span></div><div><b>${euro(s.cost_eur)}</b><span>PAR SITE · 3 ANS · HORS FRAIS COMMUNS</span></div></div>`+
          `<p>Cumul : ${number(s.cumulative_population,1)} habitants · ${number(c.modes_at_origin)} modes au carreau d'origine.<br>${escape(s.reason)}. Visite terrain requise.</p></div></button>`;
      }).join("");
    }
    function diagnosticValue(p) {
      if(p.boundary_class!=="inclus"||p.routing_status!=="ok") return null;
      if(state.metric==="priority") return p.priority_zone?1:0;
      if(state.metric==="population") return p.population;
      return p[`${state.metric}_${state.mode}`];
    }
    function diagnosticColor(value) {
      if(value==null) return "#cad1d1";
      const thresholds=state.metric==="index"?[0,.005,.015,.03,.06]:
        state.metric==="diversity"?[0,1,2,3,4]:state.metric==="options"?[0,1,3,7,15]:
        state.metric==="population"?[0,100,300,600,1000]:[0,1];
      const colors=state.metric==="priority"?["#e3ece7","#e1a857"]:["#f1d9c0","#cde6db","#84c4b6","#369f9d","#12616d"];
      let index=0; thresholds.forEach((t,i)=>{if(value>=t) index=i;});
      return colors[index]||colors[colors.length-1];
    }
    function updateDiagnostic() {
      map("diagnostic-map"); const layer=layers["diagnostic-map"]; layer.clearLayers();
      const view=data.diagnostic_views[`${state.mode}:${state.sector}`];
      if(!view) throw new Error("Filtre diagnostic absent du pipeline");
      byId("diagnostic-stats").innerHTML=stat("Population calculable",number(view.population,1),"carreaux entiers · secteur du centroïde")+
        stat("Au moins un lieu accessible",number(view.covered_population,1),view.historical?"Archive 2022 uniquement":"offre sélectionnée non historique")+
        stat("Sans lieu accessible dans cette source",number(view.uncovered_population,1),"pas une absence de toute mobilité")+
        stat("Indice médian",number(view.median_index,4),"options / habitant · offre sélectionnée");
      const features=data.cells.features.filter(f=>state.sector==="all"||f.properties.sector===state.sector);
      L.geoJSON({type:"FeatureCollection",features}, {
        style:f=>({fillColor:diagnosticColor(diagnosticValue(f.properties)),fillOpacity:.74,
          color:f.properties.boundary_class==="inclus"?"#8aa8a3":"#8c999b",weight:.55,
          dashArray:f.properties.boundary_class==="inclus"?null:"3 3"}),
        onEachFeature:(f,l)=>{
          const p=f.properties, unknown=p.routing_status!=="ok"||p.boundary_class!=="inclus";
          l.bindPopup(`<h3>Carreau INSEE · ${escape(p.sector)}</h3>${escape(p.idcar_200m)}<br>${number(p.population,1)} habitants du carreau entier<br>`+
            (unknown?"Carreau frontalier ou origine non raccordée : exclu des totaux calculables.":
              `${number(p["options_"+state.mode])} lieux accessibles · ${number(p["diversity_"+state.mode])} modes<br>`+
              `${number(p["index_"+state.mode],5)} option / habitant<br>Raccord au réseau : ${number(p.connector_m,1)} m<br>`+
              (p.priority_zone?"Zone prioritaire (≤1 mode récent)":"Plus d'un mode récent accessible"))+
            `<div class="note">${view.historical?"ARCHIVE TCL 2022. ":""}Centroïde et raccord géométrique, pas trajet vérifié depuis chaque domicile. Millésime INSEE non confirmé.</div>`);
        }
      }).addTo(layer);
      const values=state.metric==="index"?"0 · 0,005 · 0,015 · 0,03 · ≥0,06 option/hab.":
        state.metric==="diversity"?"0 · 1 · 2 · 3 · ≥4 modes":
        state.metric==="options"?"0 · 1–2 · 3–6 · 7–14 · ≥15 lieux":
        state.metric==="priority"?"Or : ≤1 mode récent accessible · seuil fixe, indépendant du filtre de mode":
        "0 · 100 · 300 · 600 · ≥1 000 habitants par carreau entier";
      byId("diagnostic-legend").textContent=(view.historical?"ARCHIVE 2022 — ":"")+values+" · Gris : hors calcul · Aucun prorata des carreaux frontaliers.";
    }
    function updateAdvanced() {
      const s=current(), o=s.optimized;
      const series=data.scenarios.filter(p=>p.cost_scenario===state.cost&&p.equity_weight===state.equity);
      const max=Math.max(...series.map(p=>Math.max(p.optimized.population,p.reference.population)),1);
      const path=method=>series.map((p,i)=>`${i?"L":"M"}${45+p.budget_eur/420000*445},${210-p[method].population/max*175}`).join(" ");
      byId("budget-chart").innerHTML=`<svg class="chart-svg" viewBox="0 0 520 255" role="img" aria-label="Couverture Citiz selon le budget : optimisé et référence">`+
        `<path d="M45 25V210H495" fill="none" stroke="#d4dfdc"/><path d="${path("reference")}" fill="none" stroke="#a1b6bf" stroke-width="2.5"/>`+
        `<path d="${path("optimized")}" fill="none" stroke="#087e80" stroke-width="3"/><circle cx="${45+state.budget/420000*445}" cy="${210-o.population/max*175}" r="5" fill="#df4b72"/>`+
        `<text x="45" y="238">0 €</text><text x="425" y="238">420 000 €</text><text x="5" y="30">${number(max/1000,1)} k</text><text x="8" y="214">0</text></svg>`+
        '<div class="chart-legend"><span><i></i>Optimisé</span><span><i class="reference"></i>Référence</span></div>';
      const rows=[0,1].map(weight=>{
        const plan=scenarios.get(`${state.cost}:${weight}:${state.budget}`).optimized;
        return [weight?"Équité ×2":"Efficacité",number(plan.population,1),
          plan.equity_investment_share==null?"Sans investissement":number(100*plan.equity_investment_share,1)+" %",
          number(plan.priority_population,1)];
      });
      byId("equity-comparison").innerHTML=table(["Objectif","Nouveaux hab. Citiz","Investissement prioritaire","Hab. prioritaires couverts"],rows);
      const e=data.economics, chosen=e.cost_scenarios[state.cost];
      byId("economics-details").innerHTML=`<p>${escape(e.perspective)}</p><p>${escape(e.scope)}</p>`+
        '<div class="definition-list">'+
        `<div><span>Dépenses initiales / site</span><b>${euro(s.capex_per_site_eur)}</b></div><div><span>Dépenses annuelles / site</span><b>${euro(s.annual_opex_per_site_eur)}</b></div>`+
        `<div><span>Initial : sites et frais communs</span><b>${euro(s.total_capex_eur)}</b></div><div><span>Annuel : sites et frais communs</span><b>${euro(s.total_annual_opex_eur)}</b></div></div>`+
        `<p>Par site : <b>${euro(s.site_cost_eur)}</b> sur 3 ans. Frais communs du projet : `+
        `<b>${euro(o.project_fixed_eur)}</b>, facturés une seule fois si au moins un site est financé.</p>`+
        `<p>Total public = dépenses initiales + 3 × dépenses annuelles = <b>${euro(o.spent_eur)}</b>. `+
        `TTC non calculé (TVA/récupération inconnues). ${escape(e.status)}</p>`+
        `<div class="table-scroll">${table(["Poste","Montant HT","Rythme / portée","Source ou hypothèse"],chosen.components.map(c=>[
          c.label,euro(c.amount_eur),(c.frequency==="initial"?"Ponctuel":"Annuel")+" / "+(c.allocation==="site"?"site":"projet"),c.evidence]))}</div>`;
    }
    function navigate(view) {
      if(!document.querySelector(`[data-page="${view}"]`)) return;
      state.view=view;
      document.querySelectorAll("[data-page]").forEach(p=>p.hidden=p.dataset.page!==view);
      document.querySelectorAll("[data-view]").forEach(b=>{
        b.classList.toggle("active",b.dataset.view===view);
        if(b.dataset.view===view)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");
      });
      if(view==="diagnostic") updateDiagnostic();
      if(view==="optimisation") drawPlan("optimization-map",byId("plan-method").value);
      if(view==="historique"&&!byId("legacy-frame").getAttribute("src"))
        byId("legacy-frame").src=byId("legacy-frame").dataset.src;
      Object.values(maps).forEach(m=>m.invalidateSize());
      history.replaceState(null,"","#"+view);
    }
    byId("generated-date").textContent=new Date(data.generated_at).toLocaleDateString("fr-FR");
    byId("economics-sources").innerHTML=data.economics.breakdown.map(p=>
      `<p><b>${escape(p.item)}</b> — ${escape(p.treatment)}</p>`).join("")+
      data.economics.sources.map(s=>`<p><a href="${escape(s.url)}" target="_blank" rel="noopener">${escape(s.title)}</a><br>`+
        `${escape(s.pages)}<br><small>SHA-256 : ${escape(s.sha256)}</small></p>`).join("");
    Array.from(byId("cost-scenario").options).forEach(option=>{
      const example=scenarios.get(`${option.value}:0:210000`);
      option.textContent=`${option.value} · ${euro(example.site_cost_eur)}/site + ${euro(example.project_fixed_eur)} communs`;
    });
    data.diagnostic.by_sector.forEach(s=>{
      const option=document.createElement("option");option.value=s.sector;option.textContent=s.sector;byId("diagnostic-sector").appendChild(option);
    });
    const maxSector=Math.max(...data.diagnostic.by_sector.map(s=>s.citiz_uncovered_population),1);
    byId("sector-chart").innerHTML=data.diagnostic.by_sector.map(s=>`<div class="sector-row"><span>${escape(s.sector.replace(" Arrondissement",""))}</span><div class="bar-track"><div class="bar-fill" style="width:${100*s.citiz_uncovered_population/maxSector}%"></div></div><b>${number(s.citiz_uncovered_population)}</b></div>`).join("");
    byId("hypotheses").innerHTML=[
      [data.diagnostic.dense_citiz_gap_population,"habitants dans des carreaux denses (>20 000 hab/km²) et hors couverture Citiz."],
      [data.diagnostic.citiz_gap_with_velov_population,"habitants hors couverture Citiz ont néanmoins Vélo'v à cinq minutes selon le modèle."],
      [data.diagnostic.low_service_population,"habitants ont au plus un mode non historique accessible. C'est le seuil explicite d'équité."]
    ].map(([v,text])=>`<div class="hypothesis"><strong>${number(v,1)}</strong><p>${text}</p></div>`).join("");
    byId("carbon-details").innerHTML=table(["Scénario","Adoption / an","Km substitués / adoptant / an","CO₂"],data.carbon.map(s=>[
      s.name,number(100*s.adoption_share,1)+" %",number(s.substituted_km_per_adopter_year),"Non chiffré"]));
    byId("walking-details").innerHTML=table(["Paramètre","Règle"],Object.entries(data.walking).map(([k,v])=>[k,v]));
    byId("routing-quality").innerHTML=`<p><b>${number(data.diagnostic.graph_nodes)} nœuds · ${number(data.diagnostic.graph_edges)} segments.</b> `+
      `${number(data.diagnostic.unknown_population)} habitants ont une origine non raccordée et restent inconnus. `+
      `${number(data.diagnostic.boundary_population_excluded)} habitants des carreaux frontaliers exclus des totaux. `+
      `${number(data.diagnostic.unsnapped_places)} lieu non raccordé, dont ${number(data.diagnostic.unsnapped_citiz)} Citiz. `+
      `${number(data.diagnostic.low_population_cells)} carreaux calculables ont moins de 20 habitants : prudence sur l'indice par habitant.</p>`;
    byId("territory-comparison").innerHTML=table(["Périmètre","Population","Mobilité","Piéton","Citiz","Complétude","Décision"],
      data.territory_comparison.map(t=>[t.territory,t.population,t.mobility,t.walking,t.citiz,t.completeness,t.decision]));
    byId("sources-table").innerHTML=table(["Source","État","Temporalité","Collecte","Licence"],data.coverage.map(s=>[s.source,s.status,s.temporal,s.collected_at,s.licence]));
    byId("local-table").innerHTML=table(["Fichier local","Sujet","Intégration","Qualité / millésime"],data.local_sources.map(s=>[s.path,s.topic,s.status,s.quality||s.vintage]));
    byId("network-source").textContent=`Réseau OSM : ${data.network.source_url} · extrait publié ${data.network.extract_last_modified||data.network.osm_base} · ${data.network.licence}.`;
    document.querySelectorAll("[data-view],[data-goto]").forEach(b=>b.addEventListener("click",()=>navigate(b.dataset.view||b.dataset.goto)));
    byId("budget").addEventListener("input",e=>{state.budget=Number(e.target.value);updateScenario();});
    byId("cost-scenario").addEventListener("change",e=>{state.cost=e.target.value;updateScenario();});
    byId("equity").addEventListener("change",e=>{state.equity=Number(e.target.value);updateScenario();});
    [["diagnostic-mode","mode"],["diagnostic-sector","sector"],["diagnostic-metric","metric"]].forEach(([id,key])=>
      byId(id).addEventListener("change",e=>{state[key]=e.target.value;updateDiagnostic();}));
    byId("reset-diagnostic").addEventListener("click",()=>maps["diagnostic-map"].fitBounds(L.geoJSON(data.boundary).getBounds()));
    ["plan-method","show-existing","show-complement","show-routes"].forEach(id=>byId(id).addEventListener("change",()=>{
      drawPlan("optimization-map",byId("plan-method").value);updateSiteList();
    }));
    byId("site-list").addEventListener("click",event=>{
      const card=event.target.closest("[data-site]");if(!card)return;
      const c=candidates.get(card.dataset.site);map("optimization-map").setView([c.latitude,c.longitude],16,{animate:false});
      layers["optimization-map"].eachLayer(layer=>{if(layer instanceof L.Marker&&layer.getLatLng().lat===c.latitude)layer.openPopup();});
    });
    updateScenario();
    navigate(location.hash.slice(1)||"synthese");
    document.documentElement.dataset.ready="true";
  } catch (error) { fail(error); console.error(error); }
})();
