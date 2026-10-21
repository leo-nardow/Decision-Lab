(function () {
  "use strict";
  function filterPoints(points, state) {
    const selected = new Set(state.modes);
    return points.filter(p => selected.has(p.mode) &&
      (!state.district || p.district === state.district) &&
      (state.history || p.temporal_status !== "historical") &&
      (state.vehicles || p.object_kind !== "vehicle"));
  }
  function countBy(points, key) {
    const counts = {};
    points.forEach(p => { const value = p[key] || "Non renseigné"; counts[value] = (counts[value] || 0) + 1; });
    return counts;
  }
  function populationFor(cells, district) {
    return cells.filter(f => district ? f.properties.district_inside === district :
      f.properties.boundary_class === "inclus").reduce((sum, f) => sum + f.properties.population, 0);
  }
  function structurePoints(points) { return points.filter(p => p.object_kind !== "vehicle"); }
  function denseSparse(cells, places, district) {
    const counts=countBy(places.filter(p=>p.cell_id),"cell_id");
    return cells.filter(f=>f.properties.boundary_class==="inclus" &&
      (!district || f.properties.district_inside===district) &&
      f.properties.density_km2>20000 && (counts[f.properties.idcar_200m]||0)<=1)
      .map(f=>({feature:f,count:counts[f.properties.idcar_200m]||0}))
      .sort((a,b)=>b.feature.properties.density_km2-a.feature.properties.density_km2);
  }
  function metricValue(mode, data, state, points) {
    if (!data.available[mode]) return {value: null, note: "Donnée indisponible"};
    if (!state.modes.includes(mode)) return {value: null, note: "Masqué par le filtre"};
    if (["metro", "tram", "bus", "funicular"].includes(mode) && !state.history)
      return {value: null, note: "Archive 2022 désactivée"};
    return {value: points.filter(p => p.mode === mode && p.object_kind !== "vehicle").length,
      note: ["metro", "tram", "bus", "funicular"].includes(mode) ? "Référentiel historique 2022" : "Lieux répertoriés dans les sources"};
  }
  if (typeof module !== "undefined" && module.exports)
    module.exports = {filterPoints, countBy, populationFor, structurePoints, metricValue, denseSparse};
  if (typeof document === "undefined") return;
  const data = JSON.parse(document.getElementById("observatory-data").textContent);
  const number = value => new Intl.NumberFormat("fr-FR", {maximumFractionDigits: 0}).format(value);
  const escape = value => String(value == null ? "Non renseigné" : value).replace(/[&<>"']/g,
    c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  function dateLabel(value) {
    if(value==null) return "Non fourni";
    const date=new Date(typeof value==="number"?value*1000:value);
    return Number.isNaN(date.getTime())?String(value):date.toLocaleString("fr-FR");
  }
  const modes = [...new Set(data.points.map(p => p.mode))];
  const state = {modes: [...modes], district: "", history: true, vehicles: false, population: true, metric: "density_km2"};
  const historical = mode => ["metro", "tram", "bus", "funicular"].includes(mode);
  const label = mode => data.labels[mode] + (historical(mode) ? " · 2022" : "");
  document.getElementById("collection-date").textContent = "Collecte " + new Date(data.collection).toLocaleDateString("fr-FR");
  const options = document.getElementById("mode-options");
  modes.forEach(mode => {
    const item = document.createElement("label");
    item.innerHTML = '<input type="checkbox" checked value="' + escape(mode) + '"><span class="dot" style="background:' +
      data.colors[mode] + '"></span>' + escape(label(mode));
    options.appendChild(item);
  });
  const districtSelect = document.getElementById("district");
  [...data.districts.features].sort((a,b) => a.properties.district.localeCompare(b.properties.district)).forEach(f => {
    const option = document.createElement("option");
    option.value = f.properties.district; option.textContent = f.properties.nom;
    districtSelect.appendChild(option);
  });
  const quality = '<table><thead><tr><th>Source</th><th>État</th><th>Période / date de référence</th><th>Objets dans Lyon</th><th>Licence</th><th>Lien officiel</th></tr></thead><tbody>' +
    data.coverage.map(s => '<tr><td>' + escape(s.source) + '</td><td>' +
      escape(({success:"Intégrée",partial:"Partielle",failed:"Indisponible"})[s.status]||s.status) + '</td><td>' +
      escape(s.temporal==="snapshot"?"Instantané":s.temporal) + '<br>Collecte : '+
      escape(dateLabel(s.collected_at)) + '</td><td>' + (s.administrative_geometries!=null?
        number(s.administrative_geometries)+" contours · hors KPI de mobilité":
        s.local_objects == null ? "Indisponible" : number(s.local_objects)) +
      '</td><td>' + escape(s.licence) + '</td><td><a rel="noopener" target="_blank" href="' + escape(s.url) +
      '">Consulter la source</a></td></tr>').join("") + "</tbody></table>";
  document.getElementById("quality-table").innerHTML = quality;
  if (typeof L === "undefined") {
    document.getElementById("map").innerHTML = '<div class="empty-chart">Leaflet n’a pas pu être chargé. Vérifiez votre connexion Internet ; les KPI et graphiques locaux restent disponibles.</div>';
  }
  let map, boundaryLayer, populationLayer, markerLayer, districtLayer;
  if (typeof L !== "undefined") {
    map = L.map("map", {preferCanvas: true, scrollWheelZoom: false});
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
      {attribution:'© OpenStreetMap contributors', maxZoom:19}).addTo(map);
    L.control.scale({imperial:false}).addTo(map);
    boundaryLayer = L.geoJSON(data.boundary, {style:{color:"#0d344b",weight:3,fill:false}}).addTo(map);
    map.fitBounds(boundaryLayer.getBounds(), {padding:[15,15]});
    markerLayer = typeof L.markerClusterGroup === "function" ?
      L.markerClusterGroup({maxClusterRadius:40, disableClusteringAtZoom:16}) : L.layerGroup();
    markerLayer.addTo(map);
  }
  const stops = [[255,245,235],[253,212,158],[252,141,89],[215,48,31],[127,0,0]];
  function color(value) {
    const max = Math.max(...data.cells.features.map(f => f.properties[state.metric]),1);
    const scaled = Math.min(value/max,1)*4, index = Math.min(Math.floor(scaled),3), t = scaled-index;
    return "rgb(" + stops[index].map((c,i) => Math.round(c*(1-t)+stops[index+1][i]*t)).join(",") + ")";
  }
  function popup(point) {
    const rows = {
      "Mode": label(point.mode), "Objet": point.object_kind === "vehicle" ? "Véhicule individuel, pas une station" :
        point.object_kind === "parking_zone" ? "Emplacement virtuel de stationnement" : "Lieu / station répertorié",
      "Opérateur": point.operator, "Réseau": point.network, "Lignes": (point.lines || []).join(", ") || "Sans objet / non fourni",
      "Capacité": point.capacity, "Disponible à l’instant du flux": point.availability,
      "Dont électriques (si publié)": point.electric_available, "Places disponibles": point.docks_available,
      "Horodatage de disponibilité": dateLabel(point.availability_at), "Collecte": dateLabel(point.collected_at),
      "Mise à jour source": dateLabel(point.updated_at), "Période": point.vintage, "Licence": point.licence,
      "Coordonnées": point.latitude.toFixed(6)+", "+point.longitude.toFixed(6),
      "Regroupement": point.dedup_method, "Identifiant parent": point.parent_id
    };
    if(point.object_kind==="vehicle") {
      rows["Retour imposé"]=({roundtrip_station:"Au point de départ",any_station:"À une station autorisée",
        free_floating:"Libre dans la zone autorisée"})[point.return_constraint] || point.return_constraint;
      rows["Propulsion"]=point.propulsion_type;
      rows["Déjà réservé"]=point.is_reserved==null?"Non renseigné":point.is_reserved?"Oui":"Non";
      rows["Indisponible"]=point.is_disabled==null?"Non renseigné":point.is_disabled?"Oui":"Non";
    }
    return '<div class="popup-title">' + escape(point.name) + '</div>' +
      (point.temporal_status === "historical" ? '<p class="popup-historical">ARCHIVE TCL 2022 — pas l’offre actuelle</p>' : "") +
      Object.entries(rows).map(([key,value]) => '<div class="popup-row"><b>' + escape(key) + '</b> · ' + escape(value) + '</div>').join("") +
      '<a target="_blank" rel="noopener" href="' + escape(point.source_url) + '">Source officielle</a>';
  }
  function updateMap(filtered) {
    if (!map) return;
    if (populationLayer) map.removeLayer(populationLayer);
    const cells = data.cells.features.filter(f => !state.district || f.properties.district_ids.includes(state.district));
    if (state.population) {
      const cellCounts=countBy(structurePoints(filtered).filter(p=>p.cell_id),"cell_id");
      populationLayer = L.geoJSON({type:"FeatureCollection",features:cells}, {
        style:f => ({fillColor:color(f.properties[state.metric]),fillOpacity:.63,weight:.6,color:"#8b969e",
          dashArray:f.properties.boundary_class === "frontalier" ? "3 3":null}),
        onEachFeature:(f, layer) => {
          const p=f.properties;
          layer.bindPopup('<div class="popup-title">Carreau INSEE</div><b>'+escape(p.idcar_200m)+'</b><br>'+
            number(p.population)+' habitants du carreau entier<br>'+number(p.density_km2)+' hab/km²<br>'+
            number(cellCounts[p.idcar_200m]||0)+' lieux dans ce carreau selon les filtres<br>'+
            'Superficie du carreau : 40 000 m²<br>Millésime : '+escape(p.vintage)+'<br>'+
            (p.boundary_class==="frontalier" ? '<b>Carreau frontalier : population non attribuable exactement à Lyon.</b><br>':"")+
            'Source : '+escape(p.source));
          layer.on("mouseover",()=>layer.setStyle({weight:2}));
          layer.on("mouseout",()=>populationLayer.resetStyle(layer));
        }
      }).addTo(map);
    }
    if (districtLayer) map.removeLayer(districtLayer);
    if (state.district) districtLayer=L.geoJSON(data.districts.features.filter(f => f.properties.district===state.district),
      {style:{color:"#087f8c",weight:3,fill:false,dashArray:"6 4"}}).addTo(map);
    markerLayer.clearLayers();
    const symbols={metro:"M",tram:"T",bus:"B",rail:"S",citiz:"C",velov:"V",funicular:"F",charging:"E",parking:"P",park_ride:"P+R",scooter_parking:"D"};
    const markers=filtered.map(p=>{
      const c=data.colors[p.mode] || "#64748b";
      let marker;
      if (p.object_kind!=="vehicle") {
        marker=L.marker([p.latitude,p.longitude],{icon:L.divIcon({className:"",html:'<div class="pin" style="background:'+c+'">'+
          escape(symbols[p.mode] || "•")+'</div>',iconSize:[27,27],iconAnchor:[13,13]})});
      } else marker=L.circleMarker([p.latitude,p.longitude],{radius:p.object_kind==="vehicle"?3:5,color:"#fff",weight:1,fillColor:c,fillOpacity:.95});
      marker.bindPopup(popup(p),{maxWidth:330}).bindTooltip(escape(p.name)+" · "+escape(label(p.mode)));
      return marker;
    });
    if (typeof markerLayer.addLayers === "function") markerLayer.addLayers(markers);
    else markers.forEach(m=>markerLayer.addLayer(m));
    document.getElementById("legend-title").textContent=state.metric==="density_km2"?"Habitants / km² du carreau entier":"Habitants par carreau entier";
    document.getElementById("legend-max").textContent=number(Math.max(...data.cells.features.map(f=>f.properties[state.metric])));
  }
  const plotLayout={paper_bgcolor:"transparent",plot_bgcolor:"transparent",font:{family:'Inter, Segoe UI, Arial',size:12,color:"#405c70"},
    margin:{l:135,r:20,t:15,b:45},xaxis:{gridcolor:"#eef2f6",zeroline:false},yaxis:{automargin:true},showlegend:false};
  function emptyChart(id,message) {
    if (typeof Plotly !== "undefined") Plotly.purge(id);
    document.getElementById(id).innerHTML='<div class="empty-chart">'+escape(message)+'</div>';
  }
  function plot(id,traces,layout) {
    if (typeof Plotly === "undefined") { emptyChart(id,"Bibliothèque graphique indisponible."); return; }
    const element=document.getElementById(id);
    if (element.querySelector(".empty-chart")) element.innerHTML="";
    Plotly.react(element,traces,Object.assign({},plotLayout,layout),{responsive:true,displaylogo:false,displayModeBar:false});
  }
  function charts(places) {
    if (!places.length) {
      ["modes-chart","operators-chart","density-chart","diversity-chart"].forEach(id=>emptyChart(id,
        state.modes.length ? "Aucun lieu observé pour ces filtres. Cela ne prouve pas une absence d’offre." :
          "Vue population seule : activez un mode pour consulter les indicateurs de mobilité."));
      return;
    }
    const counts=Object.entries(countBy(places,"mode")).sort((a,b)=>a[1]-b[1]);
    plot("modes-chart",[{type:"bar",orientation:"h",y:counts.map(([m])=>label(m)),x:counts.map(([,v])=>v),
      marker:{color:counts.map(([m])=>data.colors[m])},text:counts.map(([,v])=>number(v)),textposition:"outside",cliponaxis:false,
      hovertemplate:"%{y}<br>%{x} lieux<extra></extra>"}],{});
    const operators=Object.entries(countBy(places,"operator")).sort((a,b)=>b[1]-a[1]);
    const top=operators.slice(0,10);
    if (operators.length>10) top.push(["Autres opérateurs",operators.slice(10).reduce((sum,[,v])=>sum+v,0)]);
    top.reverse();
    plot("operators-chart",[{type:"bar",orientation:"h",x:top.map(([,v])=>v),y:top.map(([name])=>name),
      marker:{color:"#168995"},hovertemplate:"%{y}<br>%{x} lieux<extra></extra>"}],{margin:{l:155,r:20,t:15,b:45}});
    const bands=["0-2 500","2 500-10 000","10 000-20 000",">20 000","Hors carreau publié"];
    const modeNames=counts.map(([m])=>m);
    const z=modeNames.map(m=>bands.map(b=>places.filter(p=>p.mode===m&&(p.density_band||"Hors carreau publié")===b).length));
    if (places.length<3) emptyChart("density-chart","Trop peu de points pour une comparaison territoriale interprétable.");
    else plot("density-chart",[{type:"heatmap",x:bands,y:modeNames.map(label),z:z,
      colorscale:[[0,"#f1f6f9"],[.2,"#a3d5d6"],[1,"#087f8c"]],colorbar:{title:{text:"Lieux"},thickness:10},
      hovertemplate:"%{y}<br>Densité : %{x} hab/km²<br>%{z} lieux<extra></extra>"}],
      {margin:{l:155,r:50,t:15,b:65},xaxis:{title:{text:"Densité du carreau entier · hab/km²"}},showlegend:false});
    const sectors={};
    places.forEach(p=>{const key=p.district || "Limite / indéterminé";if(!sectors[key]) sectors[key]=new Set();sectors[key].add(p.mode);});
    const sectorsSorted=Object.entries(sectors).sort(([a],[b])=>b.localeCompare(a));
    plot("diversity-chart",[{type:"bar",orientation:"h",x:sectorsSorted.map(([,set])=>set.size),
      y:sectorsSorted.map(([d])=>d.length===1?"Lyon "+d+(d==="1"?"er":"e"):d),
      marker:{color:"#0d8b8b"},hovertemplate:"%{y}<br>%{x} modes observés<extra></extra>"}],
      {xaxis:{dtick:1,title:{text:"Modes distincts observés"}}});
  }
  function card(name,value,note,color) {
    return '<article class="kpi" style="--mode:'+color+'"><span class="label">'+escape(name)+'</span>'+
      '<strong class="'+(value==null?"unavailable":"")+'">'+(value==null?"Indisponible":number(value))+'</strong><small>'+escape(note)+'</small></article>';
  }
  function update() {
    const filtered=filterPoints(data.points,state), places=structurePoints(filtered);
    let cards=card("Population des carreaux entièrement inclus",populationFor(data.cells.features,state.district),
      "Champ fiscal · millésime non confirmé · pas le total municipal","#087f8c");
    ["citiz","metro","tram","bus","velov","rail"].forEach(mode=>{
      const metric=metricValue(mode,data,state,filtered);
      cards+=card(data.labels[mode]+(historical(mode)?" · archive 2022":""),metric.value,metric.note,data.colors[mode]);
    });
    const other=places.filter(p=>!["citiz","metro","tram","bus","velov","rail"].includes(p.mode)).length;
    cards+=card("Autres lieux et infrastructures",state.modes.length?other:null,"Emplacements Dott, parkings, recharge… · hors véhicules","#64748b");
    document.getElementById("kpi-grid").innerHTML=cards;
    document.getElementById("map-count").textContent=number(places.length)+" lieux visibles · "+
      number(filtered.length-places.length)+" véhicules instantanés affichés · "+
      (state.district?"Lyon "+state.district+"e":"Lyon entière")+
      " · population indépendante des filtres de mode";
    const occupied=new Set(places.map(p=>p.cell_id).filter(Boolean));
    document.getElementById("insights").innerHTML='<div class="insight-number">'+number(occupied.size)+
      '</div><div class="insight-label">carreaux publiés contenant au moins un lieu sélectionné</div>'+
      '<div class="insight-number">'+number(new Set(places.map(p=>p.mode)).size)+
      '</div><div class="insight-label">modes représentés dans les sources et filtres sélectionnés</div>';
    updateMap(filtered); charts(places);
    const structuralModes=new Set(data.points.filter(p=>p.object_kind!=="vehicle"&&
      (state.history||p.temporal_status!=="historical")).map(p=>p.mode));
    const dense=document.getElementById("dense-cells");
    if(!state.modes.some(m=>structuralModes.has(m))) {
      dense.textContent="Activez un mode de lieux avec des données retenues pour effectuer ce croisement.";
    } else {
      const rows=denseSparse(data.cells.features,places,state.district).slice(0,12);
      dense.innerHTML=rows.length?'<table><thead><tr><th>Carreau</th><th>Habitants</th><th>Hab/km²</th>'+
        '<th>Lieux observés</th><th>Carte</th></tr></thead><tbody>'+rows.map(({feature,count})=>{
          const p=feature.properties;
          return '<tr><td>'+escape(p.idcar_200m)+'</td><td>'+number(p.population)+'</td><td>'+
            number(p.density_km2)+'</td><td>'+number(count)+'</td><td><button data-cell="'+
            escape(p.idcar_200m)+'">Zoomer</button></td></tr>';
        }).join("")+'</tbody></table>':"Aucun carreau ne correspond à ces critères et filtres.";
    }
  }
  document.getElementById("dense-cells").addEventListener("click",event=>{
    const button=event.target.closest("[data-cell]");
    if(!button||!map) return;
    const feature=data.cells.features.find(f=>f.properties.idcar_200m===button.dataset.cell);
    if(feature) {
      map.fitBounds(L.geoJSON(feature).getBounds(),{padding:[35,35],maxZoom:17});
      document.getElementById("map").scrollIntoView({behavior:"smooth",block:"center"});
    }
  });
  options.addEventListener("change",()=>{
    state.modes=Array.from(options.querySelectorAll("input:checked")).map(i=>i.value);
    document.querySelectorAll("[data-preset]").forEach(b=>b.classList.remove("active"));update();
  });
  document.querySelectorAll("[data-preset]").forEach(button=>button.addEventListener("click",()=>{
    const preset=button.dataset.preset;
    state.modes=modes.filter(m=>preset==="all" || (preset==="citiz"&&["citiz","station_car_vehicle"].includes(m)) ||
      (preset==="transit"&&data.transitModes.includes(m)) || (preset==="shared"&&data.sharedModes.includes(m)));
    options.querySelectorAll("input").forEach(i=>{i.checked=state.modes.includes(i.value);});
    document.querySelectorAll("[data-preset]").forEach(b=>b.classList.toggle("active",b===button));update();
  }));
  districtSelect.addEventListener("change",()=>{
    state.district=districtSelect.value;update();
    if(map) map.fitBounds(state.district&&districtLayer?districtLayer.getBounds():boundaryLayer.getBounds(),{padding:[20,20]});
  });
  [["historical-toggle","history"],["vehicles-toggle","vehicles"],["population-toggle","population"]].forEach(([id,key])=>{
    document.getElementById(id).addEventListener("change",event=>{state[key]=event.target.checked;update();});
  });
  document.getElementById("metric").addEventListener("change",event=>{state.metric=event.target.value;update();});
  document.getElementById("reset-map").addEventListener("click",()=>{if(map)map.fitBounds(boundaryLayer.getBounds(),{padding:[20,20]});});
  update();
})();
