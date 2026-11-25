"""Page d'administration du gardien des règles (lot 7) : file de validation, relecture, correction, décision.

Connexion par le SSO du hub (session opaque côté serveur). Chaque action exige une session de gardien, un jeton
CSRF lié à la session et l'en-tête Origin du service ; GET reste sans effet d'écriture.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates
from starlette.responses import RedirectResponse

from rpg_rules.core.identity import Forbidden
from rpg_rules.core.repository import NotFound
from .render import render_markdown
from .routes import TEXT
from .sso import HEADERS, csrf, form_fields, login_redirect, register_sso

ROOT = Path(__file__).parent
STATUSES = ("proposed", "requested", "validated", "rejected", "superseded", "revoked")
LABELS = {
    "fr": {"title": "File de traduction des règles", "intro": "Propositions de traduction en briques à relire. Une règle proposée ne s’exécute pas tant que vous ne l’avez pas validée.",
           "proposed": "Proposées", "requested": "Demandées", "validated": "Validées", "rejected": "Refusées", "superseded": "Remplacées",
           "revoked": "Retirées", "empty": "Aucune règle dans cette liste.", "target": "Règle", "author": "Auteur", "date": "Date",
           "rationale": "Justification de l’agent", "text": "Texte de la règle", "current": "Recette en vigueur", "proposal": "Recette proposée",
           "none": "Aucune (texte seul)", "validate": "Valider", "reject": "Refuser", "revoke": "Retirer la traduction",
           "note": "Note (facultative)", "correct": "Recette à valider (modifiable pour corriger)", "history": "Historique",
           "status": "Statut", "logout": "Se déconnecter", "forbidden": "Accès réservé au gardien des règles.", "back": "Retour à la file",
           "done": "Décision enregistrée.", "invalid": "Recette ou décision refusée : vérifiez le JSON et les briques.",
           "requested_by": "Demandée par", "origin": "Origine", "version": "Version du catalogue", "corrected": "corrigée par le gardien",
           "model": "Modèle"},
    "en": {"title": "Rule translation queue", "intro": "Brick translations awaiting review. A proposed rule is not executed until you validate it.",
           "proposed": "Proposed", "requested": "Requested", "validated": "Validated", "rejected": "Rejected", "superseded": "Superseded",
           "revoked": "Revoked", "empty": "No rule in this list.", "target": "Rule", "author": "Author", "date": "Date",
           "rationale": "Agent rationale", "text": "Rule text", "current": "Recipe in force", "proposal": "Proposed recipe",
           "none": "None (text only)", "validate": "Validate", "reject": "Reject", "revoke": "Revoke translation",
           "note": "Note (optional)", "correct": "Recipe to validate (edit to correct)", "history": "History",
           "status": "Status", "logout": "Log out", "forbidden": "Restricted to the rules guardian.", "back": "Back to the queue",
           "done": "Decision recorded.", "invalid": "Recipe or decision refused: check the JSON and the bricks.",
           "requested_by": "Requested by", "origin": "Origin", "version": "Catalog version", "corrected": "corrected by the guardian",
           "model": "Model"},
}


def pretty(value):
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) if value is not None else ""


def register_admin(app, repo, translations, identity, settings, *, transport=None):
    sso = register_sso(app, settings, identity, transport=transport)
    templates = Jinja2Templates(directory=ROOT / "templates")

    def chosen_language(request):
        lang = request.query_params.get("lang") or request.cookies.get("lang")
        return lang if lang in ("fr", "en") else "fr"

    def guardian(request):
        cookie = request.cookies.get(sso.cookie)
        principal = sso.principal(cookie)
        if not principal.guardian:
            raise Forbidden("Not a rules guardian")
        return principal, cookie

    def render(request, template, code=200, **values):
        lang = chosen_language(request)
        edition = values.get("edition")
        metadata = repo.metadata(edition, lang)
        citation = metadata["attribution"]
        params = dict(request.query_params)
        params["lang"] = "en" if lang == "fr" else "fr"
        response = templates.TemplateResponse(request=request, name=template, status_code=code, context={
            "request": request, "lang": lang, "t": TEXT[lang], "l": LABELS[lang], "license": metadata["license"],
            "citation": "\n\n".join(citation.values()) if isinstance(citation, dict) else citation,
            "switch_url": request.url.path + "?" + urlencode(params), "pretty": pretty, **values})
        response.headers.update(HEADERS)
        return response

    def guarded(request, view):
        try:
            principal, cookie = guardian(request)
        except HTTPException as exc:
            if exc.status_code == 401:
                return login_redirect(request)
            raise
        except Forbidden:
            return render(request, "admin_forbidden.html", 403, title=LABELS[chosen_language(request)]["forbidden"])
        return view(principal, cookie)

    @app.get("/admin/translations", include_in_schema=False)
    def admin_queue(request: Request, status: str = "proposed", offset: int = 0, edition: str | None = None):
        if status not in STATUSES or offset < 0:
            raise HTTPException(422)

        def view(principal, cookie):
            ed = edition or repo.default_edition()
            lang = chosen_language(request)
            result = translations.queue(ed, status, None, lang, 50, offset)
            return render(request, "admin_queue.html", edition=ed, status=status, statuses=STATUSES, result=result,
                          principal=principal, csrf_token=csrf(cookie), title=LABELS[lang]["title"])
        return guarded(request, view)

    def detail(request, translation_id, edition, principal, cookie, message=None, code=200, draft=None):
        ed = edition or repo.default_edition()
        lang = chosen_language(request)
        item = translations.get(ed, translation_id, lang)["data"]
        rule = translations.rule(ed, item["target"], lang)["data"]
        texts = [{"title": t["title"], "body": render_markdown(t["text_md"] or "", [], ed, lang)} for t in rule["texts"][lang]]
        return render(request, "admin_detail.html", code, edition=ed, item=item, rule=rule, texts=texts, message=message,
                      draft=draft if draft is not None else pretty(item["recipe"]), principal=principal,
                      csrf_token=csrf(cookie), title=item["target"])

    @app.get("/admin/translations/{translation_id}", include_in_schema=False)
    def admin_detail(request: Request, translation_id: int, edition: str | None = None, done: str | None = None):
        def view(principal, cookie):
            message = LABELS[chosen_language(request)]["done"] if done else None
            return detail(request, translation_id, edition, principal, cookie, message)
        return guarded(request, view)

    @app.post("/admin/translations/{translation_id}/decision", include_in_schema=False)
    async def admin_decide(request: Request, translation_id: int, edition: str | None = None):
        if request.headers.get("Origin") != sso.ui_origin:
            raise HTTPException(403)
        form = await form_fields(request, {"csrf_token", "decision", "note", "recipe"})

        def view(principal, cookie):
            if not secrets.compare_digest(csrf(cookie), form.get("csrf_token", "")):
                raise HTTPException(403)
            ed = edition or repo.default_edition()
            payload = {"decision": form.get("decision", ""), "note": form.get("note") or None}
            try:
                if payload["decision"] == "validate" and form.get("recipe", "").strip():
                    payload["recipe"] = json.loads(form["recipe"])
                translations.decide(ed, translation_id, payload, principal, chosen_language(request))
            except (ValueError, NotFound) as exc:
                if isinstance(exc, NotFound):
                    raise
                return detail(request, translation_id, ed, principal, cookie, LABELS[chosen_language(request)]["invalid"], 422,
                              draft=form.get("recipe"))
            query = urlencode({"done": payload["decision"], **({"edition": edition} if edition else {})})
            return RedirectResponse(f"/admin/translations/{translation_id}?{query}", 303, headers=HEADERS)
        return guarded(request, view)
