# Correction de portabilité — HX Edit Unbound

## Cause identifiée

Le paquet SFX historique `build-installer.ps1` copiait explicitement le dossier `.venv` du poste de développement dans le payload (`src`, convertisseurs, outils et `.venv`). Sous Windows, les lanceurs `python.exe`/`pythonw.exe` d'un venv ne sont pas des interpréteurs autonomes : ils consultent `pyvenv.cfg`, dont `home = ...` désigne l'installation Python d'origine. Un venv fabriqué par Alex avec Python 3.13 pouvait donc chercher `C:\Users\Alex\AppData\Local\Programs\Python\Python313\pythonw.exe` sur la machine destinataire et échouer.

Le script `start.ps1` avait en outre une solution de repli vers `.venv` sans contrôler si son Python de base existait. Le flux Inno était plus sûr en n'incluant pas le venv : il copie le Python de base et les paquets dans `{app}\runtime`. La correction conserve ce modèle portable, préfère explicitement ce runtime dans les lanceurs et interdit de republier `.venv` via le packager SFX.

## Fichiers remplacés

Remplacer les scripts/configurations correspondants dans le dossier source du projet par les versions ici :

- `start.ps1` et `demo-workbench.ps1` : runtime installé prioritaire; le recours à `.venv` est refusé avec un message clair si le `home` de `pyvenv.cfg` ne contient pas l'interpréteur nécessaire.
- `setup.ps1` : version corrigée déjà livrée auparavant, conservée; elle valide l'interpréteur de base local, supprime uniquement un `.venv` de projet non valide (après contrôles de sécurité) et le recrée avec le Python trouvé par le lanceur système `py`.
- `HX-Edit-Unbound.iss` et `build-inno.ps1` : empaquetage du Python de base et des site-packages installés, contrôle des entrées `.pth` à chemin absolu.
- `build-installer.ps1` : retrait de `.venv` de la liste de payload SFX.
- `test-portable-runtime.py` : vérifications statiques de non-régression.

## Rebuild / remise en état

1. Remplacer les fichiers ci-dessus dans le projet par les versions livrées.
2. Pour réparer un déploiement qui utilise le packager SFX historique, reconstruire le setup avec le `build-installer.ps1` corrigé et réinstaller/déployer le nouveau paquet. L'application créera son `.venv` local via `setup.ps1` si aucun runtime portable n'est fourni.
3. Pour Inno Setup, exécuter `build-inno.ps1` sur le poste de build avec son environnement de développement prêt. Le script n'envoie pas `.venv` à Inno; Inno copie le runtime de base et les dépendances sous `{app}\runtime`.
4. Sur l'installation existante, relancer `setup.ps1` corrigé si un venv est cassé. Il sera reconstruit sur le Python installé sur cette machine. Le runtime Inno existant, s'il est présent, est préféré par les lanceurs.
5. Exécuter `python test-portable-runtime.py` depuis ce répertoire avant publication.

Aucune installation système ou opération sur le poste d'origine n'est effectuée par ces changements.
