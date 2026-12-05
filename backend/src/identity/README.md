# identity

Quem são os colaboradores: a tabela `tbl_users` e os papéis (`user`, `admin`, `auditor`).

Não tem rotas próprias por agora; o login e o "quem sou" estão em `auth/`. A gestão de
utilizadores pelo administrador (listar, desativar, mudar o papel) e, mais tarde, a
sincronização com o Entra ID entram aqui.

Superfície pública (o que outros módulos podem importar):

| O quê | Para quê |
|---|---|
| `models.User` | chaves estrangeiras e o utilizador autenticado (`core.security.CurrentUser`) |
| `enums.UserRole` | verificar papéis |
| `repositories.UserRepository` | procurar utilizadores por id, username ou email |
| `schemas.UserResponse` | devolver um utilizador numa resposta |
