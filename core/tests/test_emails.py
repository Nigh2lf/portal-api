from core.services.email import BrevoEmailService, EmailMessage, NullEmailService, get_email_service


def test_without_key_uses_null_service(settings):
    settings.BREVO_API_KEY = ""
    assert isinstance(get_email_service(), NullEmailService)
    assert get_email_service().send_html(to_email="a@a.com", subject="x", html_content="<p>x</p>").ok is False


def test_with_key_uses_brevo(settings):
    settings.BREVO_API_KEY = "chave"
    settings.EMAIL_SENDER_NAME = "Portal"
    settings.EMAIL_SENDER_ADDRESS = "no-reply@portal.com"
    service = get_email_service()
    assert isinstance(service, BrevoEmailService)
    payload = service.build_payload(EmailMessage(to_email="a@a.com", to_name="Ana", subject="Oi", html_content="<p>oi</p>", reply_to="v@v.com", tags=["t"]))
    assert payload["sender"] == {"name": "Portal", "email": "no-reply@portal.com"}
    assert payload["to"] == [{"email": "a@a.com", "name": "Ana"}]
    assert payload["htmlContent"] == "<p>oi</p>"
    assert payload["replyTo"] == {"email": "v@v.com"}
    assert payload["tags"] == ["t"]


def test_brevo_failure_does_not_raise(mocker):
    service = BrevoEmailService(api_key="k", sender_name="P", sender_email="p@p.com")
    mocker.patch("core.services.email.brevo.urllib.request.urlopen", side_effect=OSError("down"))
    assert service.send(EmailMessage(to_email="a@a.com", subject="x", html_content="x")).ok is False


def _message(sender_email=""):
    return EmailMessage(to_email="a@x.com", subject="s", html_content="<p>x</p>", sender_name="Serra", sender_email=sender_email)


def test_brevo_resends_with_default_sender_when_domain_rejected(mocker):
    from core.services.email.base import SendResult

    service = BrevoEmailService(api_key="k", sender_name="P", sender_email="no-reply@padrao.com")
    rejected = SendResult(False, error='Brevo HTTP 400 Bad Request: {"message":"Sending has been rejected because the sender you used no-reply@serraimoveis.com is not valid."}')
    post = mocker.patch.object(service, "_post", side_effect=[rejected, SendResult(True, message_id="m1")])

    result = service.send(_message("no-reply@serraimoveis.com"))

    assert result and result.message_id == "m1"
    assert [c.args[0].sender_email for c in post.call_args_list] == ["no-reply@serraimoveis.com", ""]
    assert "recusado" in result.error


def test_brevo_does_not_resend_other_failures(mocker):
    from core.services.email.base import SendResult

    service = BrevoEmailService(api_key="k", sender_name="P", sender_email="no-reply@padrao.com")
    post = mocker.patch.object(service, "_post", return_value=SendResult(False, error="Brevo HTTP 401 Unauthorized: unrecognised IP address"))

    assert not service.send(_message("no-reply@serraimoveis.com"))
    assert post.call_count == 1
