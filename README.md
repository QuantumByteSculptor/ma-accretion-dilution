# M&A Accrétion / Dilution

`ma-accretion-dilution` est un simulateur local qui compare l’effet sur le bénéfice par action (BPA) de l’acquéreur pour une même cible au même prix. Le tableau affiche trois scénarios côte à côte, 100 % dette, 100 % actions et un mix personnalisable de trésorerie, de dette et d’actions.

## Lancer le simulateur

Sur macOS, double-cliquez sur **Simulateur M&A.app** dans le dossier du projet. L’application ouvre le tableau de bord dans sa propre fenêtre et utilise un interpréteur Python 3.9 ou plus récent déjà installé sur le Mac. La version fournie a été compilée pour Apple Silicon et cible macOS 13 ou plus récent.

Pour reconstruire le lanceur et son icône sur votre Mac avec les outils de développement d’Apple, utilisez `bash macos/build.sh`. Le script inclut une copie du tableau de bord dans le paquet macOS. Relancez-le après une modification du tableau de bord pour mettre à jour l’application.

### Depuis un navigateur

Avec Python 3.9 ou plus récent, depuis le dossier du projet :

```bash
python3 dashboard.py
```

Ouvrez [le tableau de bord local](http://127.0.0.1:8000). Les résultats se recalculent à chaque modification. Utilisez **Rétablir l’exemple** pour revenir aux hypothèses de départ. Le serveur utilise uniquement la bibliothèque standard de Python. Pour changer le port, utilisez `python3 dashboard.py --port 8001`.

Saisissez les résultats nets et les synergies en M€ par an, le prix offert en M€, le nombre d’actions en millions et le cours en €/action. Le taux de la dette et les synergies sont saisis avant impôt. Le rendement de la trésorerie est saisi après impôt, avec une valeur initiale de 0 %. Les trois parts de financement doivent totaliser exactement 100 %. Si le mix est incomplet ou invalide, les scénarios 100 % dette et 100 % actions restent visibles.

## Lire et exporter les résultats

- Le **pont du BPA** détaille les contributions de la cible, des intérêts nets, de la trésorerie, des synergies et des nouvelles actions, en €/action. Les cellules sont arrondies à l’affichage.
- La **sensibilité du mix** varie le prix offert de −20 % à +20 % par pas de 10 % et le taux de dette de −2 à +2 points par pas d’un point, autour du cas saisi. Le tableau indique le prix ou le taux qui rendrait le BPA neutre, à l’autre hypothèse constante. La grille respecte les bornes du moteur et bascule en €/action si le BPA initial est nul.
- **Télécharger le CSV** exporte les hypothèses, les unités, les trois scénarios et le pont du BPA. Le fichier est encodé en UTF-8 avec BOM, séparé par des points-virgules et utilise la virgule décimale. Un mix valide est nécessaire pour exporter les trois scénarios.

## Calcul en année pleine

- **BPA initial** = résultat net de l’acquéreur ÷ actions existantes.
- **Nouvelles actions** = prix offert × part en actions ÷ cours par action.
- **Intérêts après impôt** = prix offert × part de dette × taux de dette avant impôt × (1 − taux d’impôt).
- **Coût d’opportunité de la trésorerie** = prix offert × part de trésorerie × rendement net saisi.
- **Résultat net pro forma** = résultats nets de l’acquéreur et de la cible + synergies après impôt − intérêts après impôt − coût d’opportunité de la trésorerie.
- **BPA pro forma** = résultat net pro forma ÷ (actions existantes + nouvelles actions).
- **Écart de BPA** = (BPA pro forma − BPA initial) ÷ valeur absolue du BPA initial. L’écart en pourcentage est indéfini si le BPA initial est nul. Le statut reste déterminé par le sens de variation du BPA, même lorsque celui-ci est négatif.
- **Seuil total de synergies après impôt** = maximum entre zéro et (BPA initial × nouvelles actions + intérêts après impôt + coût d’opportunité de la trésorerie − résultat net de la cible). Le montant additionnel est le manque à combler après prise en compte des synergies saisies, avec un plancher à zéro.

Le rendement de la cible correspond à son résultat net rapporté au prix offert. Le seuil de financement affiché pondère le taux de dette après impôt, le rendement net de la trésorerie et le rendement bénéficiaire de l’acquéreur (BPA initial ÷ cours) par leurs parts respectives. Ce dernier terme est un seuil de comparaison pour le BPA et peut être négatif lorsque l’acquéreur est déficitaire. Le modèle suppose des intérêts entièrement déductibles et une année pleine, hors frais et ajustements comptables.

Le calcul du BPA pro forma suit l’approche du Corporate Finance Institute. [How to Build a Merger Model, section 5](https://corporatefinanceinstitute.com/resources/financial-modeling/build-merger-model/)

## Cas de contrôle

L’acquéreur réalise 100 M€ de résultat net et compte 50 millions d’actions à 25 €, soit un BPA initial de 2,00 €. La cible réalise 10 M€ de résultat net et le prix offert est de 200 M€. Un taux de dette de 6,25 % et un taux d’impôt de 20 % donnent un taux après impôt de 5 %. Les synergies saisies sont nulles.

| Scénario | Nouvelles actions | BPA après deal | Écart | Synergies après impôt pour retrouver 2,00 € |
| --- | ---: | ---: | ---: | ---: |
| 100 % dette | 0 | 2,00 € | 0,00 % | 0 M€ |
| 100 % actions | 8 millions | 1,90 € | −5,17 % | 6 M€ |
| 50 % dette / 50 % actions | 4 millions | 1,94 € | −2,78 % | 3 M€ |

## Tests

```bash
python3 -m unittest -v
```

Les tests du formulaire s’exécutent avec Node.js et utilisent le même moteur Python dans un environnement DOM simulé.

```bash
node --test test_dashboard_ui.js
```

## Licence

Ce projet est distribué sous [licence MIT](LICENSE).
