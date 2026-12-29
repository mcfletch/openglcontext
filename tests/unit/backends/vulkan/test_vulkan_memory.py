"""Sharing device memory: the free ranges of a block, and the blocks of a pool.  No Vulkan."""
import pytest

from OpenGLContext.backends.vulkan.memory import MemoryPool, Ranges


class TestRanges:
    def test_ranges_are_taken_at_their_alignment(self):
        ranges = Ranges(1024)
        assert ranges.take(100, 1) == 0
        assert ranges.take(100, 256) == 256
        assert ranges.take(100, 1) == 100, 'the gap the alignment left is used'

    def test_a_block_with_no_room_refuses(self):
        ranges = Ranges(256)
        assert ranges.take(200, 1) == 0
        assert ranges.take(100, 1) is None

    def test_freed_ranges_join_their_neighbours(self):
        ranges = Ranges(300)
        first, second, third = ranges.take(100, 1), ranges.take(100, 1), ranges.take(100, 1)
        ranges.give(first, 100)
        ranges.give(third, 100)
        assert not ranges.empty
        ranges.give(second, 100)
        assert ranges.empty
        assert ranges.take(300, 1) == 0

    def test_a_range_given_twice(self):
        ranges = Ranges(100)
        at = ranges.take(10, 1)
        ranges.give(at, 10)
        with pytest.raises(ValueError, match='is free'):
            ranges.give(at, 10)


class Driver:
    """Blocks as numbers, so that what the pool asks of a driver is seen."""

    def __init__(self):
        self.made, self.freed = [], []

    def allocate(self, key, size):
        self.made.append((key, size))
        return len(self.made)

    def free(self, handle):
        self.freed.append(handle)


@pytest.fixture
def driver():
    return Driver()


@pytest.fixture
def pool(driver):
    return MemoryPool(driver.allocate, driver.free, block_size=1000, first_block_size=1000)


def test_a_kinds_first_block_is_a_sixteenth_of_the_size_and_each_after_it_twice_the_one_before(driver):
    """A program that makes a few small buffers of a kind holds a few megabytes for them, not a block of 64."""
    pool = MemoryPool(driver.allocate, driver.free, block_size=1600)
    for _ in range(50):
        pool.allocate('host', 60, 1)
    assert [size for _key, size in driver.made] == [100, 200, 400, 800, 1600, 1600]


def test_a_request_beyond_the_next_block_has_a_block_that_holds_it(driver):
    pool = MemoryPool(driver.allocate, driver.free, block_size=1600)
    pool.allocate('host', 300, 1)
    pool.allocate('host', 300, 1)
    pool.allocate('host', 60, 1)
    assert [size for _key, size in driver.made] == [400, 800]


def test_small_allocations_share_a_block(pool, driver):
    first, second = pool.allocate('host', 100, 4), pool.allocate('host', 100, 4)
    assert first.handle == second.handle and first.offset != second.offset
    assert driver.made == [('host', 1000)]


def test_each_kind_of_memory_has_blocks_of_its_own(pool, driver):
    assert pool.allocate('host', 10, 1).handle != pool.allocate('device', 10, 1).handle


def test_a_large_allocation_has_a_block_to_itself(pool, driver):
    large = pool.allocate('host', 600, 1)
    small = pool.allocate('host', 10, 1)
    assert large.handle != small.handle and driver.made[0] == ('host', 600)
    pool.release(large)
    assert driver.freed == [large.handle]


def test_a_full_block_is_followed_by_another(pool, driver):
    made = [pool.allocate('host', 400, 1) for _ in range(3)]
    assert len({each.handle for each in made}) == 2


def test_one_empty_block_of_a_kind_is_kept(pool, driver):
    made = [pool.allocate('host', 400, 1) for _ in range(4)]
    for each in made:
        pool.release(each)
    assert len(driver.freed) == 1
    again = pool.allocate('host', 400, 1)
    assert len(driver.made) == 2 and again.handle not in driver.freed


def test_closing_frees_every_block(pool, driver):
    pool.allocate('host', 100, 1)
    pool.allocate('device', 100, 1)
    pool.close()
    assert sorted(driver.freed) == [1, 2]


def test_a_request_longer_than_any_free_range_is_refused_until_ranges_join():
    ranges = Ranges(100)
    kept = [ranges.take(10, 1) for _ in range(10)]
    for index in range(0, 10, 2):
        ranges.give(kept[index], 10)
    assert ranges.take(11, 1) is None
    ranges.give(kept[1], 10)
    assert ranges.take(30, 1) == kept[0]
    assert ranges.take(10, 1) == kept[4]


def test_the_longest_range_is_found_again_after_it_is_taken():
    ranges = Ranges(100)
    first = ranges.take(60, 1)
    assert first == 0 and ranges.take(41, 1) is None
    assert ranges.take(40, 1) == 60 and ranges.take(1, 1) is None


@pytest.mark.serial
def test_the_time_to_take_a_range_does_not_grow_with_the_gaps_that_alignment_left():
    """Buffers of 300 bytes at 256 apart leave a gap that none of them fits in; a few thousand gaps are as quick to find room among as a thousand."""
    from OpenGLContext.testing.scaling import check_scaling

    def prepare(count):
        ranges = Ranges(1 << 40)
        for _ in range(count):
            ranges.take(300, 256)

        def take():
            for number in range(200):
                ranges.take(1000 + number, 256)
        return take

    check_scaling(prepare, n=1000, most=3.0)


def test_what_a_pool_holds_is_its_blocks_and_what_of_them_no_resource_has(pool):
    assert pool.held() == (0, 0)
    first = pool.allocate('image', 300, 1)
    pool.allocate('image', 5000, 1)
    assert pool.held() == (6000, 700)
    pool.release(first)
    assert pool.held() == (6000, 1000)


def test_trimming_frees_the_empty_block_that_is_kept_and_no_other(pool, driver):
    used = pool.allocate('used', 10, 1)
    pool.release(pool.allocate('empty', 10, 1))
    assert pool.blocks == 2
    pool.trim()
    assert pool.blocks == 1
    pool.release(used)
