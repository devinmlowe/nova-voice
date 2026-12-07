"""render_fillers: writes each phrase's Kokoro WAV to the fillers dir."""
from cascade import render_fillers as rf


def test_renders_each_phrase_to_a_named_wav(tmp_path):
    asked = []

    def fetch(text, voice):
        asked.append((text, voice))
        return b"RIFF-" + text.encode()

    paths = rf.render(["Mm-hmm.", "Uh-huh."], "af_heart", tmp_path, fetch)
    assert asked == [("Mm-hmm.", "af_heart"), ("Uh-huh.", "af_heart")]
    assert [p.name for p in paths] == ["mm-hmm.wav", "uh-huh.wav"]
    assert (tmp_path / "mm-hmm.wav").read_bytes() == b"RIFF-Mm-hmm."
