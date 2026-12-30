"""Protect the user-approved animation bytes and their transparent loops."""

import hashlib
from pathlib import Path

from PIL import Image

PIXEL_ART = (
    Path(__file__).parents[1]
    / "custom_components"
    / "ev_charge_tracker"
    / "frontend"
    / "pixel-art"
)

# The files keep their historically served names for compatibility. Their hashes
# are the exact approved GIFs, not re-encoded copies or still PNG previews.
APPROVED = {
    "idle.gif": ((887, 295), 22, "4da871d7a595132e9828236bd0194b60af12e7beeaac4bdff28721d42afe7dbf"),
    "cargador_esperando_ochentero_waiting_doc_v2.gif": ((887, 295), 30, "db598193b1479388bca50a24f6e9340461b055262c9267854bb0e2b3b09531ce"),
    "coche_carga_fondo_transparente.gif": ((887, 295), 72, "e72d3f9c0461192270419ac273d7170e2575d30aef89466089bccac40d9849b3"),
    "cargador_error_ochentero_pause_arcade.gif": ((887, 295), 120, "1743d85386cc468367cb0fde2db0cc19843d2088891822c1843bdce6bdc4dff4"),
    "cargador_error_ochentero_stop_arcade.gif": ((887, 295), 120, "c9d5541bc52c2987248ec6757d7bc644b672effe37bef281f7f5cbb50c38daf0"),
    "carga_completa_ochentera_charged_solid.gif": ((724, 362), 6, "6660a3869f55bb584972fac18f789d59d1a4084a2c105213c499a6d19e4b223b"),
    "unavailable.gif": ((887, 295), 30, "5f6539af907848f3c205923b3122677d8e7ff5219fe2df186f5d8589d2552483"),
    "not_configured.gif": ((887, 295), 30, "dd3d4f9738edfb4f5e63af3836140a69a81416d86ee6be94d21e9472df600384"),
    "alerta_anomalia_ochentera.gif": ((887, 295), 30, "825f757bff11cc055e1a8760bb25ba7bf8f7a9b016f5016041884ccf7ed20aba"),
    "cargador_error_ochentero.gif": ((887, 295), 30, "255b5808bfd50dae8474a4070aaf765a3965f8b0d99ba3cfa5a8ede5e3969fbd"),
}


def test_approved_state_scenes_are_unchanged_animated_transparent_gifs():
    assert len(APPROVED) == 10
    for name, (size, frame_count, digest) in APPROVED.items():
        path = PIXEL_ART / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, name
        with Image.open(path) as gif:
            assert gif.format == "GIF" and gif.size == size, name
            assert gif.n_frames == frame_count and gif.info["loop"] == 0, name
            for index in range(gif.n_frames):
                gif.seek(index)
                assert gif.info["duration"] > 0, (name, index)
                assert gif.convert("RGBA").getchannel("A").getextrema() == (0, 255), (name, index)
