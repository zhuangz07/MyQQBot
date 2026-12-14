def msg_text(text):
    return {
        "type": "text",
        "data": {"text": text}
    }


def msg_at(qq_id):
    return {
        "type": "at",
        "data": {"qq": str(qq_id)}
    }


def msg_reply(message_id):
    return {
        "type": "reply",
        "data": {"id": str(message_id)}
    }


def msg_image(file):
    return {
        "type": "image",
        "data": {"file": file}
    }


def msg_face(face_id):
    return {
        "type": "face",
        "data": {"id": str(face_id)}
    }