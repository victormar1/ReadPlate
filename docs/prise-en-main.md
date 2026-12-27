# Première figure avec ReadPlate 0.6.0

**Du BAM ou du CRAM à la figure, tout se fait dans le navigateur.** ReadPlate Web tient dans un seul fichier HTML. Une fois ce fichier sur ton ordinateur, tu peux couper le réseau. Tu n’as besoin ni de Python, ni de WSL, ni d’un serveur pour l’utiliser.

[**Ouvrir ReadPlate Web**](https://readplate.pubmatcher.fr/) · [Guide illustré en français](https://readplate.pubmatcher.fr/fr/) · [Essayer les cinq exemples](https://readplate.pubmatcher.fr/demo.html) · [Télécharger le HTML hors ligne](browser.md#get-the-file) · [Accueil du projet](../README.md) · [Aide du logiciel de bureau](../studio/guide.fr.txt) · [Documentation complète en anglais](README.md)

## Utiliser le site

Sur [ReadPlate Web](https://readplate.pubmatcher.fr/), deux choix sont proposés en haut de la page.

- **Open your files** permet de choisir ton BAM ou ton CRAM et les fichiers associés sur ton ordinateur. Le navigateur analyse la région localement et crée les téléchargements. Suis les étapes 3 et 4 ci-dessous.
- **Try the demo** ouvre cinq exemples précalculés dans un autre onglet. Clique sur **FR** dans la démo pour l’utiliser en français.

**Save offline app** enregistre l’application seule, sans les données de ta session. L’hébergeur peut voir la requête d’ouverture de la page. Pour des données sensibles, utilise une copie vérifiée hors ligne sur un poste autorisé.

## Essayer hors ligne

1. [Vérifie l’empreinte SHA-256 du fichier](browser.md#get-the-file), puis ouvre `ReadPlate-Web-0.6.0.html` dans une version récente de Chrome sur ordinateur. Le navigateur analyse le BAM synthétique intégré. Dans **Explore**, la figure montre 90 des 240 alignements retenus.
2. Dans **Sampling alerts**, ouvre la liste avec **Browse all**, filtre sur `57D` et sélectionne le résultat. Tu retrouves dans **Evidence** les quatre lectures absentes du dessin. Reviens avec **Back to locus** puis sélectionne **All rows**. La profondeur reste identique.
3. Pour tes fichiers, clique sur **Open files** dans le HTML hors ligne ou **Open your files** sur le site. Sélectionne le BAM et son BAI ou CSI, ou le CRAM avec son CRAI, le FASTA d’origine non compressé et son FAI. Clique sur **Read header**, vérifie le chromosome, saisis la région et clique sur **Analyze window**. Les données restent sur ton poste.
4. Choisis **Export** ou **Add to plate** pour assembler jusqu’à huit panneaux du même jeu de données. Tu peux enregistrer le PDF vectoriel, le SVG, le PNG, les effectifs et les méthodes. Garde **Project JSON** et les fichiers d’origine pour refaire l’analyse.

La démo publique et `docs/demo.html` proposent uniquement des exemples précalculés. Pour attribuer les lectures avec WhatsHap ou vérifier la géométrie du SVG à l’export, utilise le moteur installé.

## Installer le moteur de la version 0.6.0

[Télécharge le code source de la v0.6.0](https://github.com/victormar1/ReadPlate/archive/refs/tags/v0.6.0.zip) et extrais le ZIP dans un dossier local. Ouvre le dossier qui contient `wheels.lock`. Tu peux déjà ouvrir `docs/demo.html` hors ligne pour explorer les cinq exemples.

- **Windows x64** · Prévois Python 3.13 x64 et Ubuntu 24.04 ou 22.04 sous WSL. [Vérifie le nom de la distribution](installation.md#check-windows-and-wsl), puis [télécharge les dépendances](installation.md#download-the-wheels) et lance l’installation.
- **Linux x86-64 ou WSL** · Avec Python 3.12 ou 3.10, [installe le moteur en ligne de commande](installation.md#linux-engine).
- **Poste sans accès à Internet** · [Prépare un kit hors ligne](installation.md#offline-kit) sur une autre machine. Le ZIP de code source seul nécessite encore le téléchargement initial des dépendances.

Après installation, vérifie le moteur avec `.\ReadPlate.cmd --diagnose --json` sous Windows ou `.venv/bin/python -m readplate --diagnose --json` sous Linux. Vérifie que `ok`, `report.render`, `report.cram` et `report.whatshap` valent `true`.

## Choisir le bon outil

| Besoin | Outil |
| --- | --- |
| Découvrir les exemples | [Démo](web-studio.md), accessible aussi avec [demo.html](demo.html) hors ligne. Elle ne permet pas de charger un fichier. |
| Lire un fichier indexé sans installer le moteur | [ReadPlate Web](browser.md), [en ligne](https://readplate.pubmatcher.fr/) ou dans le fichier autonome **ReadPlate-Web-0.6.0.html**. Fournis le BAM et son BAI ou CSI, ou le CRAM avec CRAI, FASTA d’origine non compressé et FAI. |
| Régler une figure à la taille de la revue | [Local Studio](local-studio.md), lancé par **ReadPlate Studio.cmd**. Le navigateur pilote le moteur local. |
| Traiter une série sous Windows | [Application de bureau](../studio/guide.fr.txt), lancée par **ReadPlate.cmd** sans argument, ou [ligne de commande](cli.md). |

La suite du guide utilise le moteur installé et les données synthétiques fournies. Pour un travail réel, garde les fichiers, les projets et les exports dans un répertoire privé non synchronisé, hors du dépôt. Les coordonnées, les légendes et les tableaux peuvent suffire à identifier un cas.

## Retrouver quatre lectures absentes de la figure

1. Lance **ReadPlate Studio.cmd**. Garde la fenêtre de lancement et l’onglet ouverts. Choisis **Français** puis **Accueil → Lancer l’exemple**.
2. Dans **Explorer**, regarde la fenêtre `syn1:1001-1360`. La profondeur tient compte des 240 alignements retenus. Le dessin en montre 90, soit 45 par haplotype.
3. Dans les alertes d’échantillonnage, repère `57D` en 1157–1213 et choisis **Examiner**. Dans **Lectures**, parcours les quatre alignements. Aucun n’a été tiré pour le dessin. Une recherche de `57N` à la même position ne donne aucun résultat.
4. Reviens à la région. Choisis **Afficher toutes les lectures** pour voir les 240 lignes, puis **Rétablir les limites** pour retrouver la sélection initiale. Garde la graine par défaut.

**Comment lire le résultat ?** La cible est la délétion de 64 bases en 1157–1220. Sur 120 alignements HP1 qui chevauchent la cible, 78 ont exactement ces deux bornes et 42 ont d’autres bornes. Aucun des 120 alignements HP2 n’a cette délétion exacte. Parmi les 45 lignes HP1 affichées, 32 ont les bornes exactes. Utilise les effectifs complets pour la légende. [Exemple de légende en anglais](manuscript.md#a-caption-you-can-check)

## Préparer un panneau de 135 mm

1. Dans **Export**, choisis **Panneau A → Personnaliser la figure**. Le préréglage **135 mm** change la largeur. Règle la hauteur à **52 mm**, la résolution à **600 ppp** et **Hauteur des traits** à **85 %**. Laisse la taille du texte en mode automatique.
2. Clique sur **Actualiser l’aperçu** ou appuie sur **Ctrl+Entrée**. Le dernier aperçu validé reste visible tant que les modifications sont en attente. Le bouton **2×** agrandit seulement l’affichage.
3. Vérifie les bornes, les petites interruptions et les textes à la taille finale. Choisis **Retour à l’export** puis **Enregistrer l’archive vérifiée**. Sélectionne un dossier parent privé. Le logiciel crée un sous-dossier contenant neuf fichiers.

Garde le dossier entier. Le PDF sert à la soumission, le SVG à une éventuelle retouche des libellés sur une copie et le PNG à la prévisualisation. Les six autres fichiers sont `report.json`, `settings.json`, `methods.txt`, `depth.tsv`, `mismatches.tsv` et `sampling.tsv`.

**Enregistrer la sélection** conserve les fichiers choisis pour l’article. Pour reprendre cette version dans une planche, choisis **Ajouter cette version à la planche**. Garde son archive complète pour pouvoir vérifier les fichiers d’origine.

## Composer et retrouver une planche

1. Dans **Studio**, ouvre **Exemple A–F** ou ajoute tes propres panneaux. Clique sur **Style de tous les panneaux**. Un changement de couleur, de texte ou de hauteur des traits s’applique à tous les panneaux. Attends **Aperçu vérifié**.
2. Clique sur **Enregistrer le style** pour récupérer un petit fichier JSON que tu peux réutiliser avec **Charger un style**. Ce fichier garde les réglages graphiques et les dimensions, sans titre, coordonnées, chemins ni filtres.
3. Ouvre **Disposition → Placement libre**. Déplace un cadre, utilise sa poignée ou saisis ses dimensions en mm. Les coordonnées commencent sous l’en-tête. Les cadres peuvent se toucher. S’ils se chevauchent, déplace-les avant d’exporter.
4. Pour détailler un événement, choisis le panneau puis **Ajouter un zoom lié**. Le détail garde les lignes de la fenêtre d’origine. Les effectifs de sa légende concernent la fenêtre mère.
5. Relis **Contrôle d’impression** et **Légende pour l’article**. Contrôle les libellés, les espaces et les lignes à la taille finale du PDF. La légende anglaise est une proposition à relire.
6. Clique sur **Retour à la planche** puis **Enregistrer la révision**. Laisse cochée l’option qui inclut les pistes ouvertes pour retrouver aussi A et B et leurs réglages d’export validés. Pour reprendre le projet, sélectionne `project.json` dans la révision privée. Garde les fichiers sources et leurs index à la même place. Le dossier contient des chemins privés.

## Contrôler la planche exemple

Dans **Studio → Exemple A–F**, utilise deux colonnes, une largeur de 180 mm, une hauteur de 46 mm par panneau et 600 ppp. Active la profondeur commune et la légende. Sur C, le moteur masque le libellé `Unph.` pour éviter une superposition. Les 100 lignes affichées sont toujours là. Le contrôle des fichiers peut donc réussir avec une alerte d’impression.

Passe la hauteur des panneaux à **55 mm** et recompose la planche. Vérifie que le libellé est revenu, que les effectifs sont identiques et que la hauteur totale d’environ 183 mm convient à la revue. F agrandit la fenêtre de A et garde sa sélection. Compte ces lectures une seule fois. [Recette complète et contrôles](first-plate.md)

## Contrôler et refaire la figure

Ouvre PowerShell dans le dossier ReadPlate. Remplace `results/journal` par le chemin du sous-dossier contenant `report.json`. La deuxième commande réutilise les entrées de l’exemple synthétique. Choisis un nouveau dossier de sortie à chaque calcul.

~~~powershell
.\ReadPlate.cmd --verify "results/journal" --json
.\ReadPlate.cmd --config "results/journal/settings.json" --bam examples/data/demo.bam --fasta examples/data/reference.fa --bed examples/data/exons.bed --out results/reprise --brief --json
.\ReadPlate.cmd --verify results/reprise --json
~~~

Attends `ok: true`, `report.status` égal à `matched` et une liste `report.unverified_formats` vide. Cette vérification compare les fichiers au rapport sans relire le BAM. Contrôle aussi le PDF à taille réelle et les alertes de `sampling.tsv`. Pour repartir de zéro, suis la [recette complète à 135 mm](cli.md#fit-a-journal-column).

## Passer à un fichier local

- Utilise un fichier trié par coordonnées et vérifie l’assemblage du génome, le nom exact du chromosome et l’index. Pour un CRAM, indique le FASTA d’origine à chaque analyse de région et garde le CRAI correspondant à côté du CRAM.
- Saisis une région de 100 000 bases au plus, avec la première et la dernière base incluses. Pour un intervalle BED, ajoute 1 au début et garde la fin.
- Sans tags HP utilisables, les lignes restent grises. Un VCF seul annote les sites. Pour attribuer les lectures avec WhatsHap, sélectionne explicitement ce mode avec le FASTA et un VCF phasé compatibles. Compare HP1 et HP2 à l’intérieur d’un même bloc de phase.
- Un espace dans l’alignement représente une délétion CIGAR `D`. Un trait fin représente un saut de référence `N`. Les pointillés aux extrémités projettent des bases non alignées. Ces observations ne déterminent ni un génotype ni une origine parentale.

[Obtenir de l’aide sans partager tes données](../SUPPORT.md) · [Diagnostic et réparation](installation.md#repair-or-upgrade) · [Règles de comptage](methods.md) · [Vérifier une archive](validation.md#verify-a-saved-export) · [Confidentialité](../SECURITY.md)
