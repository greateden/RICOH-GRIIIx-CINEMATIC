"""Consume a return before the outstanding IIIx start reply in test RAM."""
from itertools import product

from . import finish
from .imaging import TEMP
from .liveview import map_objects
from .movie import EVENT, MAPS
from .reader import require
from .recording import (CURRENT, FLAGS, LOOKUP, MOVIE, PENDING, apply_movie,
                        message, update)
from .restart import (ACTIVE, CHANGE, PHASE, READY, configure_clip, copy_test,
                      prepare, settle, tick)
from .standby import return_pending


def snapshot(t, maps):
    return dict(selector=t.read(CURRENT, 4), map_id=maps.index(t.read(LOOKUP, 4)),
                movie=t.read(MOVIE, 1), change=t.read(CHANGE, 2), flags=t.read(FLAGS, 4),
                pending=t.read(PENDING, 1), phase=t.read(PHASE, 1), active=t.read(ACTIVE, 1),
                movie_event=t.read(EVENT+1334, 1))


def quiet(t):
    for _ in range(3):
        require(not update(t) and not t.read(ACTIVE, 1), 'Activity in returned view')


def resume(base, maps, gate, mode, event, deliver):
    """No new recording command. Vary entry, the movie event and the missing input."""
    t = copy_test(base)
    if deliver:
        if gate == 'start_reply':
            message(t, 0x4010029)
        elif gate == 'config_reply':
            reply = TEMP+0x43020
            t.write(reply, 8, 1)
            message(t, 0x4010022, reply)
        elif gate == 'active_reply':
            message(t, 0x4010024, 0)
    quiet(t)
    if mode:
        require(message(t, 0x190003) and t.read(FLAGS, 4) == 65, 'Mode request with record pending')
        require(apply_movie(t) == 1, 'Movie selector')
        settle(t, outstanding=64)
    t.write(EVENT+1334, 1, int(event))
    sent, events = [], []
    supply_ready = gate == 'config_reply' or (gate == 'ready' and deliver)
    for count in range(1, 5):
        # Supply readiness only after the phase change, as in configure_clip.
        if supply_ready and t.read(PHASE, 1):
            t.write(MAPS+45056+1764, 1, 0)
            t.write(READY, 1, 1)
            supply_ready = False
        sent.extend(p['message'] for p in update(t))
        if t.read(ACTIVE, 1):
            events = tick(t)
        if sent or events:
            break
    return dict(mode=mode, event=event, deliver=deliver, updates=count, sent=sent, callbacks=events,
                final=snapshot(t, maps))


def cancel(u):
    base = map_objects(u)[0]
    initial, _, maps = prepare(base, None)
    finish.prepare_service(base)
    gates = {}

    def save(name):
        gates[name] = copy_test(base)

    configure_clip(base, maps, pause=save)
    rows = []
    for gate, t in gates.items():
        require(message(t, 0x190004) and t.read(FLAGS, 4) == 66, 'Pending return')
        t.write(EVENT+1334, 1, 0)  # Supply the ordinary view event.
        return_pending(t, initial)
        changes = settle(t, outstanding=64)
        quiet(t)
        # At the movie-event gate the only missing input is the event itself.
        inputs = (None,) if gate == 'movie_event' else (False, True)
        cases = [resume(t, maps, gate, *args)
                 for args in product((False, True), (False, True), inputs)]
        rows.append(dict(gate=gate, changes=changes, returned=snapshot(t, maps), cases=cases))
    return dict(camera_tested=False, queue_order_measured=False, new_record_command=False,
                quiet_updates=3, max_updates_after_inputs=4, returns=rows)
