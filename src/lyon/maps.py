"""Folium choropleth of actual squares, with explicit boundary-cell semantics."""

import html

import branca.colormap as cm
import folium
from branca.element import MacroElement, Template
from folium.plugins import Fullscreen, MarkerCluster

COLORS = {"citiz": "#c63832", "gtfs": "#245ba6", "gbfs": "#16856a"}
LABELS = {"citiz": "Citiz - observations locales", "gtfs": "Transports GTFS - arrets regroupes",
          "gbfs": "Autres stations GBFS - observations locales"}


def build_map(boundary, cells, mobility, output, density=False):
    center = boundary.to_crs("EPSG:2154").geometry.centroid.to_crs("EPSG:4326").iloc[0]
    result = folium.Map(location=[center.y, center.x], zoom_start=12, tiles="OpenStreetMap",
                        prefer_canvas=True, control_scale=True)
    value = "density_km2" if density else "population"
    caption = ("Habitants / km2 du carreau entier" if density
               else "Habitants du carreau entier (200 x 200 m)")
    palette = cm.LinearColormap(["#fff5eb", "#fdd49e", "#fc8d59", "#d7301f", "#7f0000"],
                               vmin=0, vmax=max(float(cells[value].max()), 1), caption=caption)
    fields = ["idcar_200m", "population", "area_m2", "density_km2", "vintage",
              "source", "boundary_class", "density_scope", "citiz_count", "gtfs_count", "gbfs_count"]
    display = cells[fields + ["geometry"]].copy()
    # Only the display is clipped. Population and density retain full-cell meaning.
    display.geometry = display.geometry.intersection(boundary.to_crs(cells.crs).geometry.iloc[0])
    display = display.to_crs("EPSG:4326")
    aliases = ["Identifiant", "Population du carreau entier", "Surface du carreau entier (m2)",
               "Densite du carreau entier (hab/km2)", "Millesime", "Source",
               "Relation a Lyon", "Portee de la densite", "Citiz observees",
               "GTFS observes", "Autres GBFS observes"]
    folium.GeoJson(
        display.to_json(drop_id=True), name="Population - carreaux INSEE 200 m",
        style_function=lambda feature: {
            "fillColor": palette(feature["properties"][value]), "fillOpacity": 0.72,
            "color": "#555" if feature["properties"]["boundary_class"] == "frontalier" else "#999",
            "weight": 0.6, "dashArray": "3 3" if feature["properties"]["boundary_class"] == "frontalier" else None,
        },
        highlight_function=lambda feature: {"weight": 2, "fillOpacity": 0.9},
        tooltip=folium.GeoJsonTooltip(fields=fields, aliases=aliases, localize=True),
        popup=folium.GeoJsonPopup(fields=fields, aliases=aliases, localize=True, max_width=520),
    ).add_to(result)
    palette.add_to(result)
    folium.GeoJson(boundary.to_json(), name="Commune Lyon 69123",
                   style_function=lambda feature: {
                       "color": "#152d46", "weight": 3, "fill": False},
                   tooltip="Lyon - commune 69123, neuf arrondissements").add_to(result)
    stations = mobility["stations"]
    from src.lyon.integration import MODE_COLORS, MODE_LABELS
    enriched = "mode" in stations.columns
    categories = sorted(stations["mode"].unique()) if enriched else list(COLORS)
    for category in categories:
        label = MODE_LABELS[category] if enriched else LABELS[category]
        if enriched and stations.loc[stations["mode"].eq(category), "temporal_status"].eq("historical").all():
            label += " (archive 2022)"
        group = folium.FeatureGroup(name=label).add_to(result)
        cluster = MarkerCluster().add_to(group)
        selected = stations["mode"].eq(category) if enriched else stations.category.eq(category)
        for row in stations.loc[selected].to_dict("records"):
            fields_station = {
                "Nom": row["station_name"], "Operateur": row["operator_name"],
                "Reseau": row["network_name"], "Mobilite": row["mobility_type"],
                "Modes GTFS relies": row["transport_modes"], "Latitude": row["latitude"],
                "Longitude": row["longitude"], "Capacite": row["capacity"],
                "Collecte": row["retrieved_at"], "Dataset source": row["source_dataset_id"],
                "Ressource source": row["source_resource_id"],
            }
            if enriched:
                fields_station.update({
                    "Objet": row["object_kind"], "Lignes": ", ".join(row.get("lines") or []),
                    "Periode": row["vintage"], "Licence": row["licence"],
                    "Disponibilite instantanee": row.get("availability"),
                    "Date de disponibilite": row.get("availability_at"),
                    "Methode de regroupement": row["dedup_method"],
                })
            content = "<br>".join(f"<b>{html.escape(k)}</b> : {html.escape(str(v))}"
                                 for k, v in fields_station.items())
            mode = str(row["transport_modes"])
            color = MODE_COLORS[category] if enriched else (
                     "#663399" if "metro" in mode else "#a67c00" if "train" in mode
                     else "#159792" if "tramway" in mode else COLORS[category])
            folium.CircleMarker(
                location=[float(row["latitude"]), float(row["longitude"])],
                radius=6, color=color, fill=True, fill_opacity=1,
                tooltip=html.escape(str(row["station_name"])),
                popup=folium.Popup(content, max_width=450),
            ).add_to(cluster)
    vehicles = folium.FeatureGroup(name="Vehicules partages - snapshot, non stations",
                                   show=False).add_to(result)
    for row in mobility["vehicles"].to_dict("records"):
        folium.CircleMarker(
            [float(row["latitude"]), float(row["longitude"])], radius=3, color="#bb55bb",
            popup=html.escape(f"Vehicule {row['source_vehicle_id']} ; collecte {row['retrieved_at']}"),
        ).add_to(vehicles)
    xmin, ymin, xmax, ymax = boundary.total_bounds
    result.fit_bounds([[ymin, xmin], [ymax, xmax]])
    reset = MacroElement()
    reset._template = Template("""
    {% macro script(this, kwargs) %}
    var reset = L.control({position: 'topleft'});
    reset.onAdd = function() {
      var box = L.DomUtil.create('div', 'leaflet-bar');
      var button = L.DomUtil.create('button', '', box);
      button.textContent = 'Recentrer Lyon'; button.style.padding = '8px';
      L.DomEvent.disableClickPropagation(box);
      button.onclick = function() { {{this._parent.get_name()}}.fitBounds(
        {{this.bounds|tojson}}); };
      return box;
    };
    reset.addTo({{this._parent.get_name()}});
    {% endmacro %}
    """)
    reset.bounds = [[float(ymin), float(xmin)], [float(ymax), float(xmax)]]
    reset.add_to(result)
    Fullscreen().add_to(result)
    folium.LayerControl(collapsed=False).add_to(result)
    note = (
        "Lyon 69123 | Population : millesime " + ", ".join(cells.vintage.unique())
        + "<br>Carreaux frontaliers en pointilles : contour decoupe, population et densite du carreau ENTIER."
        + "<br>Mobilite : observations de dates differentes ; TCL = ARCHIVE 2022. Pas une mesure de desserte."
        + "<br>Modes : bus bleu, tramway turquoise, metro violet, train ocre ; Citiz rouge, GBFS vert."
    )
    result.get_root().html.add_child(folium.Element(
        '<div style="position:fixed;bottom:25px;left:10px;z-index:999;'
        'background:white;padding:8px;max-width:600px;font-size:11px;">' + note + "</div>"))
    output.parent.mkdir(parents=True, exist_ok=True)
    result.save(str(output))
    return result
