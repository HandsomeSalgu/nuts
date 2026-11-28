import inspect

from app.jobs import RedisQueue


def test_socket_timeout_is_longer_than_pop_wait():
    # 연결은 첫 명령 때 맺으므로 Redis 없이도 설정 값을 확인할 수 있다
    queue = RedisQueue("redis://localhost:6379/0")
    socket_timeout = queue._redis.connection_pool.connection_kwargs["socket_timeout"]
    pop_wait = inspect.signature(RedisQueue.pop).parameters["timeout"].default

    assert socket_timeout > pop_wait
