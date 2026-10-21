# Publication statique du Mobility Decision Lab

## Etat de livraison et reserve prealable

`deploy\` est une copie autonome : aucun Python, backend, API applicative,
base de donnees, framework ou compilation au moment de consulter le site.
Les calculs sont toujours realises par les modules Python existants.
L'HTML embarque les 258 scenarios, le diagnostic, les cartes, les bassins
pietons et les bibliotheques. Les cartes demandent seulement les fonds IGN
en HTTPS, avec un repli vectoriel local. La vue historique conserve aussi
ses photographies aeriennes, clusters, graphiques et filtres.

**La validation technique ne vaut pas autorisation de redistribution.**
Ne pas rendre le dossier public avant de clarifier les reserves dans
`deploy\publication.html` et `publication_audit.json` :
Dott et Getaround ne precisent aucune licence dans le PAN ni dans leur
`system_information` (verification du 21 octobre 2026); la licence TCL est
specifique et les fiches de certaines sources Grand Lyon restent a confirmer.
L'origine/millesime exact du CSV INSEE initial reste egalement non confirme.
Toutes les couches ont ete conservees, pas masquees pour faire disparaitre
ces questions. Aucun televersement public n'a ete effectue.

Les donnees de population sont agregees; pas de compte, reservation, nom
d'usager ou cle applicative identifie dans les exports. Les identifiants et
positions de flottes des flux publics restent dans l'historique; Getaround
peut concerner des voitures de particuliers. Confirmer les droits et le
besoin de conserver ces positions avant une diffusion large.
Les instantanes ne sont pas des disponibilites en temps reel.

## Regenerer

Depuis la racine du projet, PowerShell :

```powershell
.\.venv\Scripts\python.exe -m src.lyon.decision
.\.venv\Scripts\python.exe -m src.lyon.dashboard
.\.venv\Scripts\python.exe -m src.lyon.deploy
```

La derniere commande est un conditionnement, pas une reecriture des pipelines :
elle refuse une decision obsolete ou un historique altere, copie uniquement
les fichiers listes, reecrit les cinq liens CSV et retire les inventaires
techniques de chemins de la machine du JSON public. Les scenarios sont
identiques aux sorties Python. Les fichiers locaux existants ne sont pas
supprimes. La copie historique conserve exactement son SHA-256 :
`03e85a410800a4f9313787a36185aa68a284a37f3cf32b097cfa8eb767ab4ebd`.

Audit des ressources : pas de dependance a `file://`, chemin absolu Windows,
script Python, CDN JavaScript ou chargement de donnees par un serveur.
Les mentions `file://` internes a la bibliotheque Plotly sont des tests de
protocole, pas des URLs de ressources. Les chemins web utilisent `/`,
independamment des chemins locaux Windows.

## Contenu indispensable de deploy

```text
deploy\
  index.html
  lyon_mobility_existing.html
  publication.html
  publication_audit.json
  manifest.json
  exports\
    recommended_sites.csv
    accessibility_cells.csv
    budget_scenarios.csv
    decision_kpis.csv
    carbon_assumptions.csv
  licences\
    LICENSE.leaflet.txt
    LICENSE.markercluster.txt
    LICENSE.plotly.txt
```

Les CSS, JavaScript, donnees cartographiques et scenarios sont dans les deux
HTML; aucun repertoire `src`, environnement virtuel, donnees brutes ou PDF
financier n'est a publier. Les notices de licence sont conservees; le manifeste
donne taille et empreinte de chaque fichier distribue. Environ 21,8 Mo au total
(taille susceptible de varier apres regeneration).

## Essai manuel sur HTTP

Depuis la racine, PowerShell :

```powershell
.\.venv\Scripts\python.exe -m http.server 8000 --bind 127.0.0.1 --directory .\deploy
```

Garder ce terminal ouvert puis ouvrir `http://127.0.0.1:8000/` dans Edge.
Verifier les cinq vues, budget, trois couts, equite, reference, filtres et exports.
Couper les services HTTPS externes dans le navigateur pour verifier le repli.
Arreter le serveur avec Ctrl+C. Python sert seulement au test local, jamais
a l'hebergement.

## Tests automatises

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_decision -q
.\.venv\Scripts\python.exe -m tests.check_decision_outputs
.\.venv\Scripts\python.exe -m tests.check_decision_browser
.\.venv\Scripts\python.exe -m tests.check_deploy_browser
```

Playwright utilise Edge headless. `check_deploy_browser` demarre un vrai serveur
HTTP sur loopback et un port disponible, verifie toutes les ressources du
manifeste, puis exerce le dashboard a la racine et sous
`/mobility-decision-lab/index.html`. Il ferme le serveur a la fin.
Resultats et captures : `data\metadata\deploy_ui_validation\root` et `subpath`.
Le controle sans services externes laisse les seules tuiles echouer volontairement;
il n'accepte ni erreur JavaScript ni ressource HTTP locale en erreur.

## Netlify Drop (apres levee des reserves)

1. Se connecter a Netlify, ouvrir <https://app.netlify.com/drop>.
2. Glisser **le dossier deploy lui-meme**, avec `index.html` directement dedans,
   dans la zone de depot. Ne pas glisser tout le projet ni un dossier parent.
3. Aucune commande de build, variable d'environnement ou fonction serveur.
4. Ouvrir l'URL HTTPS attribuee; verifier les cinq vues, exports CSV et
   `publication.html`. Conserver cette URL pour la soutenance.
5. Pour actualiser, regenerer localement puis deposer le nouveau dossier dans
   les deploiements manuels du **meme site**, sans creer un site different.

Documentation : <https://docs.netlify.com/deploy/create-deploys/>.

## GitHub Pages (apres levee des reserves)

La methode la plus simple ne publie **que** les fichiers statiques :

1. Creer un depot GitHub dedie, par exemple `mobility-decision-lab`, initialiser
   `main` avec un README si necessaire.
2. Dans ce depot : **Add file > Upload files**. Glisser **le contenu de deploy**
   a la racine, y compris `exports` et `licences`, puis valider le commit.
   `index.html` doit etre a la racine du depot, pas dans un sous-dossier deploy.
   Chaque fichier est inferieur a la limite de 25 Mo de l'upload web.
   Ne pas envoyer les donnees brutes ni le repertoire du projet.
3. **Settings > Pages > Build and deployment > Source : Deploy from a branch**.
4. Choisir la branche `main`, dossier **/(root)**, puis **Save**.
5. Attendre la fin du deploiement Pages affiche sur cette page, puis ouvrir
   `https://VOTRE-COMPTE.github.io/mobility-decision-lab/`.
6. Verifier aussi l'iframe historique, les cinq liens CSV et `publication.html`.
   Tous les liens sont relatifs : ce sous-chemin est explicitement teste.

Pour une mise a jour, remplacer les fichiers correspondants dans le meme depot.
Il n'est pas necessaire de deplacer les sources Python ou de creer un workflow
de compilation. Si l'on souhaite au contraire publier `deploy` depuis le depot
complet, choisir une action Pages avec `upload-pages-artifact` pointant sur
`./deploy`; GitHub ne propose pas `/deploy` dans la liste des dossiers de
publication par branche (uniquement racine ou docs).

Documentation : <https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site>.
