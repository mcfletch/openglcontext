"""A stamp counts the signals of the nodes on the paths it watches, so that work done from those nodes' places and fields is not repeated while it holds still
(``passes/device/changewatch.py``); no device."""
from pydispatch import dispatcher

from OpenGLContext.passes.device import changewatch
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.nodepath import NodePath
from OpenGLContext.scenegraph.switch import SWITCH_CHANGE_SIGNAL


def tree():
    """A path to a zone under two transforms, and the transforms."""
    zone = basenodes.Zone(size=(4.0, 4.0, 4.0))
    inner = basenodes.Transform(translation=(1.0, 0.0, 0.0), children=[zone])
    outer = basenodes.Transform(children=[inner])
    return NodePath([outer, inner, zone]), outer, inner, zone


class TestAStamp:
    def test_a_field_set_on_a_node_of_a_watched_path_is_counted(self):
        path, outer, inner, zone = tree()
        changes = changewatch.Changes()
        stamp = changes.stamp()
        stamp.watch_path(path)
        before = stamp.count
        outer.translation = (0.0, 2.0, 0.0)
        assert stamp.count > before
        before = stamp.count
        zone.size = (5.0, 5.0, 5.0)
        assert stamp.count > before

    def test_a_field_set_on_a_node_that_is_not_watched_is_not_counted(self):
        path, _outer, _inner, _zone = tree()
        changes = changewatch.Changes()
        stamp = changes.stamp()
        stamp.watch_path(path)
        before = stamp.count
        basenodes.Transform().translation = (3.0, 0.0, 0.0)
        assert stamp.count == before

    def test_a_node_that_chose_another_child_is_not_a_change_of_place(self):
        path, _outer, _inner, zone = tree()
        changes = changewatch.Changes()
        stamp = changes.stamp()
        stamp.watch_path(path)
        before = stamp.count
        dispatcher.send(signal=SWITCH_CHANGE_SIGNAL, sender=zone)
        assert stamp.count == before

    def test_two_stamps_count_each_its_own_paths(self):
        path, outer, _inner, _zone = tree()
        other, _o, _i, _z = tree()
        changes = changewatch.Changes()
        mine, theirs = changes.stamp(), changes.stamp()
        mine.watch_path(path)
        theirs.watch_path(other)
        before = theirs.count
        outer.translation = (0.0, 2.0, 0.0)
        assert mine.count > 0 and theirs.count == before

    def test_a_stamp_that_nothing_holds_is_not_kept_by_the_changes(self):
        import gc

        changes = changewatch.Changes()
        stamp = changes.stamp()
        assert len(changes._stamps) == 1  # noqa: SLF001 read as the case states
        del stamp
        gc.collect()
        assert len(changes._stamps) == 0  # noqa: SLF001 read as the case states


def test_a_signal_sent_before_a_node_was_watched_is_not_counted():
    changes, node = changewatch.Changes(), basenodes.Transform()
    stamp = changes.stamp()
    node.translation = (1.0, 0.0, 0.0)
    stamp.watch([node])
    assert stamp.count == 0
    node.translation = (2.0, 0.0, 0.0)
    assert stamp.count == 1


def test_a_signal_sent_before_the_nodes_were_forgotten_is_counted():
    changes, node = changewatch.Changes(), basenodes.Transform()
    stamp = changes.stamp()
    stamp.watch([node])
    node.translation = (1.0, 0.0, 0.0)
    stamp.forget()
    node.translation = (2.0, 0.0, 0.0)
    assert stamp.count == 1


def test_a_signal_is_kept_once_however_many_stamps_there_are():
    """What a signal costs does not grow with the stamps: they are told when one is read."""
    changes, node = changewatch.Changes(), basenodes.Transform()
    stamps = [changes.stamp() for _ in range(50)]
    for stamp in stamps:
        stamp.watch([node])
    told = []
    for stamp in stamps:
        stamp.heard = told.append
    for number in range(20):
        node.translation = (number, 0.0, 0.0)
    assert not told
    changes.settle()
    assert len(told) == len(stamps)
