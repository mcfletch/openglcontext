"""Answers kept for a path are found by the path itself and go when it does."""
import gc
import weakref

from OpenGLContext.passes.pathanswers import PathAnswers
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.nodepath import NodePath


def _path():
    shape = basenodes.Shape(geometry=basenodes.Box())
    return NodePath([basenodes.Group(children=[shape]), shape])


def test_an_answer_is_found_for_its_own_path_and_not_for_one_along_the_same_route():
    first = _path()
    twin = NodePath(list(first))
    assert first == twin and first is not twin
    answers = PathAnswers()
    answers.set(first, 'first')
    assert answers.get(first) == 'first'
    assert answers.get(twin) is None
    assert len(answers) == 1


def test_a_second_answer_replaces_the_first():
    path = _path()
    answers = PathAnswers()
    answers.set(path, 1)
    answers.set(path, 2)
    assert answers.get(path) == 2
    assert len(answers) == 1


def test_a_path_that_is_freed_leaves_no_entry_and_is_not_held():
    path = _path()
    answers = PathAnswers()
    answers.set(path, 'answer')
    gone = weakref.ref(path)
    del path
    gc.collect()
    assert gone() is None
    assert len(answers) == 0


def test_the_callback_of_a_freed_path_leaves_the_entry_of_a_path_at_its_address():
    first, second = _path(), _path()
    answers = PathAnswers()
    answers.set(first, 'first')
    key = id(first)  # noqa: OGC131 the table's own key, read to put another entry at it
    freed = answers._held[key][0]
    answers._held[key] = (weakref.ref(second), 'second')   # the address now has an entry of another path
    answers._forgetting(key)(freed)
    assert answers._held[key][1] == 'second'


def test_a_path_that_cannot_be_weakly_referenced_is_held():
    path = ('a', 'b')
    answers = PathAnswers()
    answers.set(path, 1)
    assert answers.get(path) == 1
    answers.clear()
    assert answers.get(path) is None


def test_a_table_that_is_freed_is_not_kept_by_the_paths_it_answers_for():
    path = _path()
    answers = PathAnswers()
    answers.set(path, 1)
    table = weakref.ref(answers)
    del answers
    gc.collect()
    assert table() is None
    assert path
