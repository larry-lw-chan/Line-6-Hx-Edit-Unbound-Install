# Modifications Windows

- `windows/src/start-hx-edit-nam.pyw` — ajoute une seconde tentative de lecture initiale du Floor après une courte pause lors d'un échec transitoire, et limite à environ 18 secondes la phase de lecture/application au démarrage. Ajoute également l'écran de gestion de la clé TONE3000 : saisie masquée, validation du format, sauvegarde ou suppression dans le fichier utilisateur. La variable `T3K_PUBLISHABLE_KEY` garde la priorité ; la valeur saisie n'est pas journalisée.
- `windows/src/device_connection_watch.py` — réessaie une fois l'enregistrement des notifications PnP, après une pause ; utilise le contrôle de présence à faible fréquence (15 secondes) lorsque celui-ci est disponible, en complément du suivi des notifications.
- `windows/src/tone_preview.py` — lit et valide la clé publiable depuis l'environnement ou le fichier utilisateur, et informe l'utilisateur de la marche à suivre si aucune clé valide n'est disponible. Aucune clé par défaut n'est intégrée.
- `windows/src/workbench.html` — ajoute l'entrée de menu permettant de gérer la clé TONE3000.
- `windows/src/workbench.py` — autorise la transmission de l'action de menu de gestion de clé à l'application.
