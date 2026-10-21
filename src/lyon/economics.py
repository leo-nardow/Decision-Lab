"""Public funding scenarios, not operator tariffs or a total economic appraisal."""

import math

SOURCES = [
    dict(id="dromolib", title="Dromolib / INDDIGO, Etude autopartage Drome, juillet 2025",
         url="https://dromolib.fr/wp-content/uploads/2025/10/202507-Rapport-Etude-Autopartage-Drome.pdf",
         pages="PDF 85-86, 93-95; PDF 234 = annexe Citiz, page imprimee 3",
         file="dromolib_202507.pdf"),
    dict(id="citiz", title="Citiz, Le livre blanc de l'autopartage, decembre 2025",
         url="https://www.citiz.coop/uploads/2026/01/Le-livre-blanc-de-l-autopartage-Citiz-12-2025.pdf",
         pages="14-15 : soutiens, vehicules, usages publics, electrification",
         file="citiz_202512.pdf"),
    dict(id="lyon", title="Metropole de Lyon, deliberation 2025-3243, 15 decembre 2025",
         url="https://agora.grandlyon.com/portail/seances/15-12-2025?assembly=Conseil&type=apres&role=usager&format=html",
         document_url="https://agora.grandlyon.com/portail/jsp/openfile.jsp?pdf=A9iCZwGvgK5FubNtu322bcS53GS0sK4fqUNzpPiImFcNNkx%2BTqSn6NcCoEvAfojpQXos53usMrm22QTPUoUGF6cAa90Pa%2BnvfXSUNjFtjPreMl36LBBhYVIVGVr1y4ptylqhSyipfzEAAgIxxMCzRDxnAoTNf6Nv",
         pages="10, 12, 46-49; applicable au 1er janvier 2026",
         file="lyon_2025_3243.pdf"),
]


def component(label, amount, frequency, allocation, evidence):
    return dict(label=label, amount_eur=amount, frequency=frequency,
                allocation=allocation, evidence=evidence)


def cost_scenario(name):
    components = [
        component("Forfait de demarrage : station, equipements, formation", 7250,
                  "initial", "site", "Dromolib annexe Citiz PDF 234 : a partir de; "
                  "hypothese de transposition par site, formation non mutualisee"),
        component("Engagement thermique, vehicule fourni par Citiz", 4680,
                  "annual", "site", "Dromolib p.86 : (220 + 170) EUR HT/mois x 12; "
                  "amortissement inclus, pas d'achat de voiture ajoute"),
    ]
    if name != "bas":
        components += [
            component("Communication de lancement", 500, "initial", "site", "Dromolib p.93"),
            component("Communication de lancement commune", 5000, "initial", "project", "Dromolib p.93"),
            component("Promotion annuelle", 300, "annual", "site", "Dromolib p.95"),
            component("Gestion annuelle", 360, "annual", "site", "Dromolib p.95"),
            component("Promotion et gestion communes", 6120, "annual", "project",
                      "Dromolib p.95 : 2520 + 3600; complement, pas inclus dans l'engagement"),
        ]
    if name == "haut":
        components += [
            component("Travaux additionnels sur emplacement existant", 3000, "initial", "site",
                      "Hypothese de sensibilite, en plus du forfait; aucun devis local"),
            component("Marge sur engagement operateur", 936, "annual", "site",
                      "Hypothese +20 % x 4680; incertitude de transposition 2025 vers Lyon 2026"),
        ]
    return dict(label={"bas": "Minimal", "central": "Accompagnement", "haut": "Prudent"}[name],
                components=components)


DEFAULT_ECONOMICS = dict(
    horizon_years=3, currency="EUR", tax_basis="HT", ttc_eur=None,
    perspective="Enveloppe publique brute previsionnelle HT sur trois ans, hors apports en nature. "
                "Ni cout operateur, ni cout economique total, ni rentabilite.",
    scope="Une station / une place existante / une voiture thermique fournie par l'operateur. "
          "Montage de soutien inspire de Dromolib, transpose par hypothese a Lyon; "
          "ne decrit pas le prix du marche public SPLM.",
    status="Ordres de grandeur sources + hypotheses explicites; aucun devis Citiz Lyon.",
    cost_scenarios={name: cost_scenario(name) for name in ("bas", "central", "haut")},
    sources=SOURCES,
    breakdown=[
        dict(item="Amenagement physique", treatment="2900 EUR HT = totem 900 + mise en oeuvre 2000 "
             "(Dromolib p.85); inclus dans les 7250, jamais ajoute une seconde fois."),
        dict(item="Equipements et formation", treatment="Boitier 2200 + parametrage 300 + identification 250 "
             "+ formation 1600 EUR HT (p.85). Avec 2900 : 7250. Annexe PDF 234 : forfait de depart "
             "a partir de 7250, pas un tarif universel ni un achat de voiture."),
        dict(item="Vehicule", treatment="Fourni par Citiz dans les trois variantes; amortissement "
             "170 EUR HT/mois inclus dans les 4680/an. Pas de 21000 EUR d'achat en plus."),
        dict(item="Exploitation", treatment="220 EUR HT/mois si thermique fourni par la collectivite, "
             "260 si electrique; +170 si fourni par Citiz (p.86). L'annexe PDF 234 indique "
             "2640 a 5160/an, assurance, entretien, reparations et energie. Ce sont des engagements "
             "publics, pas une comptabilite exhaustive des frais de l'operateur."),
        dict(item="Occupation du domaine public", treatment="Lyon 2025-3243 p.12/49 : 10000 EUR/an "
             "globalement de SPLM a la Metropole. Non ajoute par station, ni au soutien simule. "
             "Regime prive distinct p.46-47 : thermique 200 EUR/place/an, electrique 100, indexes ICC, "
             "plus 1,5 % du CA HT (exemption variable electrique les deux premieres annees civiles "
             "completes). Ces regimes ne sont jamais cumules. Pas de quote-part SPLM inventee."),
        dict(item="Soutiens et recettes", treatment="L'engagement est deja un soutien public : ne pas "
             "le rajouter comme subvention. Aides externes et recettes publiques non garanties, "
             "aucune deduction. Recettes usagers percues par Citiz (annexe p.3), non deduites de "
             "l'engagement sans accord. Conversion en usages publics non chiffree."),
        dict(item="Fiscalite et limites", treatment="Tous les calculs et budgets sont HT. TTC et "
             "recuperation de TVA inconnus, pas de conversion implicite. Pas d'actualisation ni "
             "de valeur residuelle. Foncier, recharge, cout d'opportunite des places, personnel "
             "interne et apports en nature non valorises. Bas : communication/gestion internalisees "
             "sans depense additionnelle supposee; central/haut : prestations budgetees. "
             "Pas de garantie sur couts immobiliers ou prix locaux."),
    ],
)


def cost_totals(economics, name):
    scenario = economics["cost_scenarios"][name]
    totals = {(allocation, frequency): 0.0
              for allocation in ("site", "project") for frequency in ("initial", "annual")}
    for item in scenario["components"]:
        amount = item["amount_eur"]
        if not math.isfinite(amount) or amount < 0:
            raise ValueError("Montant economique negatif ou non fini.")
        totals[item["allocation"], item["frequency"]] += amount
    return totals
