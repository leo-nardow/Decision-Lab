"use strict";
const assert = require("node:assert/strict");
const {filterPoints, countBy, populationFor, structurePoints, metricValue, denseSparse} =
  require("../src/lyon/assets/observatory.js");
const points = [
  {uid:"a",mode:"citiz",object_kind:"shared_station",district:"1",temporal_status:"observed"},
  {uid:"b",mode:"metro",object_kind:"public_transport_stop",district:"1",temporal_status:"historical"},
  {uid:"c",mode:"car_vehicle",object_kind:"vehicle",district:"1",temporal_status:"observed"},
  {uid:"d",mode:"velov",object_kind:"shared_station",district:"2",temporal_status:"observed"}
];
const all = {modes:["citiz","metro","car_vehicle","velov"],district:"",history:true,vehicles:false};
assert.equal(filterPoints(points, all).length, 3);
assert.equal(filterPoints(points, {...all,vehicles:true}).length, 4);
assert.equal(filterPoints(points, {...all,history:false}).length, 2);
assert.equal(filterPoints(points, {...all,district:"1"}).length, 2);
assert.equal(filterPoints(points, {...all,modes:["citiz"]}).length, 1);
assert.equal(filterPoints(points, {...all,modes:[]}).length, 0);
assert.equal(structurePoints(points).length, 3);
assert.deepEqual(countBy(structurePoints(points),"mode"),{citiz:1,metro:1,velov:1});
const data={available:{citiz:true,metro:true,velov:false}};
assert.equal(metricValue("velov",data,all,points).value,null);
assert.equal(metricValue("citiz",data,all,[]).value,0);
assert.equal(metricValue("metro",data,{...all,history:false},points).value,null);
assert.equal(metricValue("citiz",data,{...all,modes:[]},points).value,null);
const cells=[
  {properties:{population:10,boundary_class:"inclus",district_inside:"1"}},
  {properties:{population:80,boundary_class:"frontalier",district_inside:null}},
  {properties:{population:20,boundary_class:"inclus",district_inside:"2"}}
];
assert.equal(populationFor(cells,""),30);
assert.equal(populationFor(cells,"1"),10);
const denseCells=[
  {properties:{idcar_200m:"a",density_km2:20000,boundary_class:"inclus",district_inside:"1"}},
  {properties:{idcar_200m:"b",density_km2:20001,boundary_class:"inclus",district_inside:"1"}},
  {properties:{idcar_200m:"c",density_km2:30000,boundary_class:"frontalier",district_inside:null}},
  {properties:{idcar_200m:"d",density_km2:25000,boundary_class:"inclus",district_inside:"2"}}
];
assert.deepEqual(denseSparse(denseCells,[{cell_id:"b"},{cell_id:"d"},{cell_id:"d"}],"").map(r=>r.feature.properties.idcar_200m),["b"]);
assert.equal(denseSparse(denseCells,[],"1").length,1);
console.log("Filtres lies, vehicules, historique, indisponibilite et population conformes.");
