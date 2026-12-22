"""Codex SDK context controls for the session that owns the live server."""
import asyncio


def requested(messages):
    if not messages or messages[-1].get('role') != 'user':
        return False
    body = messages[-1].get('content')
    if isinstance(body, list):
        if len(body) != 1 or not isinstance(body[0], dict) or body[0].get('type') not in ('input_text', 'text'):
            return False
        body = body[0].get('text')
    return isinstance(body, str) and body.strip() == '/compact'


async def compact(session):
    """The RPC only acknowledges submission. Require both native completion events."""
    thread = session.thread_id
    if not thread or session.active_turn_id or getattr(session, '_local_chat', None):
        raise RuntimeError('需要已加载且空闲的 Codex 线程，当前未压缩。')
    while not session._events.empty():
        previous = session._events.get_nowait()
        if isinstance(previous, BaseException):
            raise previous
        if 'id' in previous:
            session._events.put_nowait(previous)
            raise RuntimeError('仍有待处理的执行器请求，未开始压缩。')
    await session._request('thread/compact/start', {'threadId': thread})
    turn_id = None
    confirmed = False
    tokens = None
    try:
        while True:
            event = await session._events.get()
            if isinstance(event, BaseException):
                raise event
            method, params = event.get('method'), event.get('params', {})
            if params.get('threadId') != thread:
                continue
            turn = params.get('turn', {})
            if method == 'turn/started' and turn.get('id'):
                turn_id = session.active_turn_id = turn['id']
            if not turn_id or params.get('turnId', turn.get('id')) != turn_id:
                continue
            if method == 'item/completed' and params.get('item', {}).get('type') == 'contextCompaction':
                confirmed = True
            if method == 'thread/tokenUsage/updated':
                tokens = params.get('tokenUsage', {}).get('last', {}).get('totalTokens')
            if method in ('turn/completed', 'turn/failed'):
                if confirmed and method == 'turn/completed' and turn.get('status') == 'completed':
                    return tokens if isinstance(tokens, int) and tokens > 0 else 0
                raise RuntimeError('执行器未确认原生压缩成功。')
    finally:
        session.active_turn_id = None

async def start_or_resume(session, params):
    """Consume only an explicitly staged handoff for this runner and workspace."""
    import sys, re, json, hashlib, logging
    from pathlib import Path
    async def fresh():
        return await session._request('thread/start', params), True
    if '--conversation-id' not in sys.argv or not session._codex_home_dir or getattr(session, '_local_chat', None):
        return await fresh()
    sid = sys.argv[sys.argv.index('--conversation-id')+1].replace('-', '')
    if not re.fullmatch('[a-f0-9]{32}', sid):
        return await fresh()
    folder = Path.home()/'.omnigent'/'context-handoff'/sid
    pending = folder/'ready.json'
    if not pending.is_file():
        return await fresh()
    claim = folder/'resuming.json'
    pending.rename(claim)
    try:
        meta = json.loads(claim.read_text('utf8'))
        tid = meta['thread']
        if not re.fullmatch('[0-9a-f-]{36}', tid) or sid != meta['session']:
            raise ValueError('invalid handoff')
        raw = (folder/'rollout.jsonl').read_bytes()
        head = json.loads(raw.split(b'\n',1)[0])['payload']
        if (hashlib.sha256(raw).hexdigest()!=meta['sha256'] or head['id']!=tid
                or Path(head['cwd']).resolve()!=Path(params['cwd']).resolve()):
            raise ValueError('handoff mismatch')
        name = meta['file']
        if not re.fullmatch(r'rollout-\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d-'+re.escape(tid)+r'\.jsonl',name):
            raise ValueError('invalid rollout name')
        dest = session._codex_home_dir/'sessions'/name[8:12]/name[13:15]/name[16:18]/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as stream:
            stream.write(raw)
        options = {k:v for k,v in params.items() if k not in ('dynamicTools',)}
        options.update(threadId=tid, excludeTurns=True)
        options['config'] = {**params.get('config',{}),'model_context_window':872000,'tool_output_token_limit':1200}
        response = await session._request('thread/resume', options)
        if response['result']['thread']['id']!=tid:
            raise ValueError('unexpected thread')
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        logging.getLogger(__name__).warning('Thread handoff failed (%s), using normal transcript replay',type(error).__name__)
        claim.replace(folder/'fallback.json')
        return await fresh()
    claim.replace(folder/'resumed.json')
    return response, False
