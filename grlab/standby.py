"""IIIx selector cross-reference and ordinary view to 24p and back in RAM."""
from .liveview import map_objects
from .movie import CONTEXT, EVENT, SYSTEM, run_selection, timing
from .precision import live_mode
from .reader import require
from .recording import (CURRENT, FLAGS, LOOKUP, MOVIE, PENDING, PROPOSED, apply_pending,
                        live_view, message, transition, update)


def catalogue(u):
    """Drive and timing are separate consumers of the same supplied selector."""
    rows = timing(u, maps=range(18))
    for selector, row in rows.items():
        row['drive'] = live_mode(u, int(selector))
    return rows


def enable_return(t):
    """Extend only a probe that follows the return branch."""
    t.allowed += [(0x534425b8, 0x5344262c), (0x53446090, 0x534460a4),
                  (0x534461f4, 0x534462dc), (0x53446310, 0x53446330)]


def return_pending(t, initial):
    """Follow an accepted mode request back through the existing selector."""
    propose_return(t, initial)
    apply_pending(t)


def propose_return(t, initial):
    """Leave the proposal pending for the event batch before consumption."""
    t.r[4] = CONTEXT
    t.run(0x53446074, (0x53446078,))
    t.run(0x5344607c, (0x53445d34,))
    require(t.r[14] == 0x53446284, 'Expected non-movie argument')
    run_selection(t, 2, t.r[14], 0x534462dc)
    require(t.read(PENDING, 1) and t.read(PROPOSED, 4) == initial, 'Return proposal')
    # Omit floating-point zoom bookkeeping. The change is already pending.
    t.run(0x53446310, (0x534460a4,))


def cycle(u, fixed):
    t = map_objects(u)[0]
    initial, obj, maps = live_view(t, fixed)
    start = [initial, maps.index(obj)]
    # Negative controls on a separate context. A transition starts afresh.
    for _ in range(24):
        require(not update(t), 'Movie send in idle view')
    require(t.read(CURRENT, 4) == initial and t.read(LOOKUP, 4) == obj
            and not t.read(FLAGS, 4) and not t.read(CONTEXT+1888, 2)
            and not any(t.read(p, 1) for p in (MOVIE, PENDING, SYSTEM+261+79)),
            'Unexpected idle change')
    require(not message(t, 0x190006) and message(t, 0x190003)
            and not message(t, 0x190006), 'Revisit direct path to recording')

    view_ranges = t.allowed.copy()
    t = map_objects(u)[0]
    row = transition(t, fixed)
    require(row['live'] == start and row['applied'] == [1, 3], 'Unexpected movie route')
    # The command is a mode change. No encoder stop or file close is implied.
    t.allowed = view_ranges
    enable_return(t)
    require(t.read(CONTEXT+1888, 2) == 1 and not message(t, 0x190004), 'Busy mode change')
    # Simulate external completion and an ordinary view event. No peripheral is running.
    t.write(CONTEXT+1888, 2, 0)
    t.write(EVENT+1334, 1, 0)
    require(message(t, 0x190004) and t.read(FLAGS, 4) & 2
            and not message(t, 0x190004), 'Return request')
    return_pending(t, initial)
    restored = [t.read(CURRENT, 4), maps.index(t.read(LOOKUP, 4))]
    require(restored == start and not t.read(MOVIE, 1) and not t.read(FLAGS, 4) & 2
            and not message(t, 0x190006), 'Failed to restore the view')
    return dict(live=start, idle_events=24, idle_sends=0, direct_record=False,
                before_mode_ready=False, movie=row['applied'], messages=row['messages'],
                return_while_busy=False, restored=restored, residual_flags=t.read(FLAGS, 4),
                remaining_change=t.read(CONTEXT+1888, 2))


def standby(u):
    return dict(camera_tested=False, selectors=catalogue(u),
                cycles=[cycle(u, fixed) for fixed in (None, 5, 4)])
