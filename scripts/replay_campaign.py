#!/usr/bin/env python3
"""齿巡台 0..47 案例的生产入口复跑驱动。

本脚本不直接 import toothwatch，而是对每个动作都启动一个真实的生产入口进程::

    python -m toothwatch --journal <档案> apply <动作> <请求 JSON 文件>

因此每个 apply 都是一次独立进程；续扫场景用 ``resume-a`` / ``resume-b`` 两个
脚本进程模拟“交班 / 重新开机”。所有请求文件都落盘在工作目录的 requests/ 下，
与值班员手工 ``apply`` 完全同一条路径。

用法::

    python3 scripts/replay_campaign.py all --workdir /tmp/tw-replay
    python3 scripts/replay_campaign.py delivery --workdir /tmp/tw-replay/delivery
    python3 scripts/replay_campaign.py resume-a  --workdir /tmp/tw-replay/resume
    python3 scripts/replay_campaign.py resume-b  --workdir /tmp/tw-replay/resume
    python3 scripts/replay_campaign.py fault-address --workdir /tmp/tw-replay/fa
    python3 scripts/replay_campaign.py fault-camera  --workdir /tmp/tw-replay/fc

仅使用 Python 标准库；被驱动的 toothwatch 同样只依赖标准库。
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / 'src'

RAIL = {'rail': 'replay', 'bounds': [0, 47], 'initial': 28,
        'service_gate': 0, 'tick_mm': [1, 1]}
DATUM_OLD = {'epoch': 'box-old', 'anchor': 36, 'raw_at_anchor': 0,
             'direction': -1, 'scale': 2, 'gauge': 'position-head',
             'observed_physical': 28, 'observed_raw': 16}
WHEELS = [('gear6', 6, 'sensor-gear6', 4),
          ('gear8', 8, 'sensor-gear8', 2),
          ('gear4', 4, 'sensor-gear4', 2)]
RUN = 'replay'
MARKER = 'target-imprint'
GOOD_PIXELS = [186, 192, 178, None]
OTHER_PIXELS = [120, 130, 125, None]


def say(text=''):
    print(text, flush=True)


class Cli:
    def __init__(self, workdir: Path):
        self.workdir = workdir
        self.journal = workdir / 'shift.ndjson'
        self.reqdir = workdir / 'requests'
        self.reqdir.mkdir(parents=True, exist_ok=True)
        self.seq = 0

    def apply(self, action, payload, *, expect_ok=True, narration=None):
        self.seq += 1
        request_path = self.reqdir / f'{self.seq:03d}-{action}.json'
        request_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                encoding='utf-8')
        if narration:
            say(f'  $ apply {action}  # {narration}')
        else:
            say(f'  $ apply {action}')
        env = dict(os.environ)
        env['PYTHONPATH'] = str(SRC) + os.pathsep + env.get('PYTHONPATH', '')
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        command = [sys.executable, '-m', 'toothwatch',
                   '--journal', str(self.journal), 'apply', action, str(request_path)]
        proc = subprocess.run(command, capture_output=True, text=True,
                              timeout=30, env=env)
        if proc.returncode == 0:
            try:
                data = json.loads(proc.stdout)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f'{action} 输出不是 JSON: {proc.stdout!r}') from exc
            return {'ok': True, 'data': data, 'stderr': proc.stderr.strip()}
        error = proc.stderr.strip()
        try:
            error = json.loads(error)['error']
        except (json.JSONDecodeError, KeyError):
            pass
        if expect_ok:
            raise RuntimeError(f'{action} 被生产入口拒绝 (rc={proc.returncode}): {error}')
        say(f'    └─ 预期内失手，入口返回 rc={proc.returncode}: {error}')
        return {'ok': False, 'error': error, 'rc': proc.returncode}

    def check_cursor(self):
        return self.apply('book-check', {})['data']['cursor']


def setup_case(cli: Cli, *, ship_order=('s8', 's6', 's4')):
    """Register the mandated rail, old zero, three heads and ship the phases."""
    cli.apply('rail-set', RAIL, narration='登记 0..47 轨道，车初始在槽 28，服务门 0')
    cli.apply('datum-set', DATUM_OLD,
              narration='控制盒旧零点：槽 36 = 原始步数 0，向小槽每刻度 +2 步')
    for wheel, pitch, sensor, _phase in WHEELS:
        cli.apply('tooth-enroll', {'wheel': wheel, 'sensor': sensor, 'pitch': pitch,
                                   'offset': 0, 'sense': 1},
                  narration=f'登记齿头 {wheel}：齿距 {pitch}，零偏移，正向')
    cli.apply('tooth-run', {'run': RUN, 'window': [0, 47], 'marker': MARKER},
              narration='建立本次巡检，登记物理窗口 0..47 与目标印记')
    rows_by_shard = {
        's8': [{'wheel': 'gear8', 'frame': 'f', 'phase': 2}],
        's6': [{'wheel': 'gear6', 'frame': 'f', 'phase': 4}],
        's4': [{'wheel': 'gear4', 'frame': 'f', 'phase': 2}],
    }
    for shard in ship_order:  # 故意按 8/6/4 的乱序分片上报
        wheel = {'s8': 'gear8', 's6': 'gear6', 's4': 'gear4'}[shard]
        phase = {'gear8': 2, 'gear6': 4, 'gear4': 2}[wheel]
        cli.apply('tooth-ship', {'run': RUN, 'shard': shard,
                                 'rows': [{'wheel': wheel, 'frame': 'f', 'phase': phase}]},
                  narration=f'分片 {shard} 上报 {wheel} 相位 {phase}（分片顺序打乱）')
    loc = cli.apply('tooth-locate', {'run': RUN},
                    narration='合并全部有效齿相（广义 CRT，齿距不互素）')['data']
    say(f'    └─ 定位结论: status={loc["status"]} candidates={loc["candidates"]} '
        f'class={loc["congruence"]["residue"]} mod {loc["congruence"]["modulus"]}')
    assert loc['status'] == 'multiple' and loc['candidates'] == [10, 34]
    return loc


def print_receipts(cli: Cli, exposure: str, move: str, handover: str):
    ho = cli.apply('handover-read', {'handover': handover})['data']
    photo = cli.apply('camera-receipt', {'exposure': exposure})['data']
    record = cli.apply('move-record', {'move': move})['data']
    lineage = cli.apply('camera-lineage', {'exposure': exposure})['data']
    bundle = ho['deliveries'][0]
    say('  ┌─ 交接包中的两份回执与照片血缘（重新开档后同样可查）:')
    say(f'  │ 控制盒原始步数回执: move={move} controller={bundle["control_receipt"]["controller"]} '
        f'epoch={bundle["control_receipt"]["epoch"]} sent_raw={bundle["control_receipt"]["sent_raw"]} '
        f'from={bundle["control_receipt"]["from"]}')
    say(f'  │ 独立到位读数回执: gauge={bundle["arrival_receipt"]["gauge"]} '
        f'observed_raw={bundle["arrival_receipt"]["observed_raw"]} '
        f'physical={bundle["arrival_receipt"]["physical"]} at_target='
        f'{bundle["arrival_receipt"]["at_target"]} distance={bundle["arrival_receipt"]["distance"]}')
    say(f'  │ 照片回执: exposure={photo["exposure"]} marker={photo["marker"]} hit={photo["hit"]} '
        f'camera_physical={photo["physical"]} pixels={len(photo["pixels"])}')
    say(f'  │ 三方一致性: plan={lineage["plan_position"]} sent_raw={lineage["sent_raw"]} '
        f'readback_raw={lineage["readback_raw"]} camera={lineage["camera_position"]} '
        f'received={lineage["received_position"]} consistent={lineage["position_consistent"]}')
    assert record['dispatch']['sent_raw'] == lineage['sent_raw']
    assert record['readback']['observed_raw'] == lineage['readback_raw']
    assert lineage['position_consistent']


def scenario_delivery(workdir: Path):
    say('=' * 72)
    say('场景一：正常交付 —— 门区先行策略（先回服务门读合格区号，再缩区实拍）')
    say('=' * 72)
    cli = Cli(workdir)
    setup_case(cli)

    sweep = cli.apply('campaign-route', {'run': RUN, 'strategy': 'sweep', 'from_physical': 28},
                      narration='对比策略 A：不进门，逐候选近邻扫描')['data']
    say(f'    └─ 逐槽扫描路线: {[(l["physical"], l["distance_ticks"]) for l in sweep["legs"]]} '
        f'合计 {sweep["route_ticks"]} 刻度，补光曝光 {sweep["camera_exposures_planned"]} 次')
    gate_pre = cli.apply('campaign-route', {'run': RUN, 'strategy': 'gate', 'from_physical': 28},
                         narration='对比策略 B：门区先行（本次选定）')['data']
    say(f'    └─ 门区路线首段: 28→0 = {gate_pre["legs"][0]["distance_ticks"]} 刻度，'
        f'门地址原始步数 {gate_pre["legs"][0]["raw_current_epoch"]}')

    cli.apply('gate-enroll', {'reader': 'zone24', 'base': 0, 'sector_ticks': 24,
                              'guard_modulus': 7}, narration='登记门台区号尺：24 刻度一区，从 0 编号')
    cli.apply('campaign-choose', {'run': RUN, 'strategy': 'gate', 'campaign': 'gate-choice'},
              narration='归档本次选定的走位策略')

    gate_plan = cli.apply('move-plan', {'run': RUN, 'move': 'replay-gate', 'physical': 0,
                                        'purpose': 'index'},
                          narration='计划回服务门 0（index 意图）')['data']
    say(f'    └─ 门移动指令地址 controller_target={gate_plan["controller_target"]}（旧零点换算）')
    cli.apply('move-go', {'move': 'replay-gate', 'controller': 'box-old'},
              narration='控制盒下发门移动数字指令')
    gate_arr = cli.apply('move-arrive', {'move': 'replay-gate', 'gauge': 'position-head',
                                         'observed_raw': 72},
                         narration='读数头独立回报原始步数 72')['data']
    say(f'    └─ 独立到位: physical={gate_arr["physical"]} at_target={gate_arr["at_target"]}')
    proof = cli.apply('gate-read', {'reader': 'zone24', 'run': RUN, 'move': 'replay-gate',
                                    'proof': 'gate-sector1', 'sector': 1, 'guard': 4,
                                    'marker': MARKER},
                      narration='在门台读到第 1 区，校验位 4 合格')['data']
    say(f'    └─ 区号证书: sector={proof["sector"]} bounds={proof["bounds"]} '
        f'与巡检窗口交集 supported={proof["supported"]}')

    routed = cli.apply('campaign-route', {'run': RUN, 'strategy': 'gate',
                                          'gate_proof': 'gate-sector1', 'from_physical': 28},
                       narration='用合格区号把候选缩小到 [24,47] 后重算扫描腿')['data']
    say(f'    └─ 缩区后有效候选={routed["effective_slots"]}，全程 '
        f'{routed["route_ticks"]} 刻度（28 去门 + 34 到 34），相机曝光 '
        f'{routed["camera_exposures_planned"]} 次（门读不触发补光）')

    cli.apply('camera-set', {'camera': 'eye', 'ceiling': 200, 'minimum_pixels': 2,
                             'minimum_mean': [90, 1]}, narration='登记实拍相机')
    plan = cli.apply('move-plan', {'run': RUN, 'move': 'replay-cand-34', 'physical': 34,
                                   'purpose': 'scan'}, narration='为唯一缩区候选槽 34 计划扫描移动')['data']
    say(f'    └─ 槽 34 的控制盒地址: sent_raw 应为 {plan["controller_target"]}')
    sent = cli.apply('move-go', {'move': 'replay-cand-34', 'controller': 'box-old'},
                     narration='向控制盒发出槽 34 原始步数指令')['data']
    arrived = cli.apply('move-arrive', {'move': 'replay-cand-34', 'gauge': 'position-head',
                                       'observed_raw': 4},
                       narration='独立读数头回报 raw=4')['data']
    say(f'    └─ 行车地址回执 sent_raw={sent["sent_raw"]}；独立到位 physical='
        f'{arrived["physical"]} at_target={arrived["at_target"]}')
    photo = cli.apply('camera-snap', {'run': RUN, 'move': 'replay-cand-34',
                                     'exposure': 'replay-photo-34', 'camera': 'eye',
                                     'marker': MARKER, 'physical': 34, 'pixels': GOOD_PIXELS},
                     narration='槽 34 实拍：模拟相机拍到目标印记')['data']
    say(f'    └─ 照片归档: exposure={photo["exposure"]} hit={photo["hit"]} '
        f'adequate={photo["quality"]["adequate"]}')

    handover = cli.apply('handover-deliver', {'run': RUN, 'handover': 'delivery-final',
                                              'note': '正常交付：门区缩区 + 槽34独立照片'})['data']
    say(f'    └─ 交接结论: verdict={handover["verdict"]} confirmed={handover["confirmed_slots"]} '
        f'pending={handover["pending_slots"]}')
    print_receipts(cli, 'replay-photo-34', 'replay-cand-34', 'delivery-final')

    # 幂等复传：把整段交付动作原样重跑一遍，档案游标与行车/曝光计数不得增长。
    cursor1 = cli.check_cursor()
    say('  ── 幂等检查：原样重传同一巡检的全部动作（新进程、同一档案）──')
    replay_cli = Cli(workdir)  # 新的序号目录？不，复用同一 requests 目录会覆盖同名序号文件
    replay_cli.seq = cli.seq
    execute_delivery_replay(replay_cli)
    cursor2 = replay_cli.check_cursor()
    cost = replay_cli.apply('move-cost', {'run': RUN})['data']
    log = replay_cli.apply('camera-log', {'run': RUN})['data']
    say(f'    └─ 游标 {cursor1} → {cursor2}（{"不变" if cursor1 == cursor2 else "增长!"}）；'
        f'实际行车 {cost["distance"]} 刻度；实际曝光 {log["exposures"]} 次')
    assert cursor1 == cursor2 and cost['distance'] == 62 and log['exposures'] == 1
    result = {'scenario': 'delivery', 'journal': str(cli.journal),
              'candidates': [10, 34], 'verdict': handover['verdict'],
              'confirmed_slots': handover['confirmed_slots'],
              'travel_ticks': cost['distance'], 'exposures': log['exposures'],
              'cursor_before_replay': cursor1, 'cursor_after_replay': cursor2,
              'idempotent': cursor1 == cursor2}
    say('SCENARIO_RESULT ' + json.dumps(result, ensure_ascii=False))
    return result


def execute_delivery_replay(cli: Cli):
    """Re-run the delivery write sequence with identical identities/payloads."""
    cli.apply('rail-set', RAIL)
    cli.apply('datum-set', DATUM_OLD)
    for wheel, pitch, sensor, _phase in WHEELS:
        cli.apply('tooth-enroll', {'wheel': wheel, 'sensor': sensor, 'pitch': pitch,
                                   'offset': 0, 'sense': 1})
    cli.apply('tooth-run', {'run': RUN, 'window': [0, 47], 'marker': MARKER})
    for shard, wheel, phase in (('s8', 'gear8', 2), ('s6', 'gear6', 4), ('s4', 'gear4', 2)):
        cli.apply('tooth-ship', {'run': RUN, 'shard': shard,
                                 'rows': [{'wheel': wheel, 'frame': 'f', 'phase': phase}]})
    cli.apply('tooth-locate', {'run': RUN})
    cli.apply('gate-enroll', {'reader': 'zone24', 'base': 0, 'sector_ticks': 24,
                              'guard_modulus': 7})
    cli.apply('campaign-choose', {'run': RUN, 'strategy': 'gate', 'campaign': 'gate-choice'})
    cli.apply('move-plan', {'run': RUN, 'move': 'replay-gate', 'physical': 0, 'purpose': 'index'})
    cli.apply('move-go', {'move': 'replay-gate', 'controller': 'box-old'})
    cli.apply('move-arrive', {'move': 'replay-gate', 'gauge': 'position-head', 'observed_raw': 72})
    cli.apply('gate-read', {'reader': 'zone24', 'run': RUN, 'move': 'replay-gate',
                            'proof': 'gate-sector1', 'sector': 1, 'guard': 4, 'marker': MARKER})
    cli.apply('camera-set', {'camera': 'eye', 'ceiling': 200, 'minimum_pixels': 2,
                             'minimum_mean': [90, 1]})
    cli.apply('move-plan', {'run': RUN, 'move': 'replay-cand-34', 'physical': 34, 'purpose': 'scan'})
    cli.apply('move-go', {'move': 'replay-cand-34', 'controller': 'box-old'})
    cli.apply('move-arrive', {'move': 'replay-cand-34', 'gauge': 'position-head', 'observed_raw': 4})
    cli.apply('camera-snap', {'run': RUN, 'move': 'replay-cand-34', 'exposure': 'replay-photo-34',
                             'camera': 'eye', 'marker': MARKER, 'physical': 34, 'pixels': GOOD_PIXELS})
    cli.apply('handover-deliver', {'run': RUN, 'handover': 'delivery-final',
                                   'note': '正常交付：门区缩区 + 槽34独立照片'})


def scenario_resume_a(workdir: Path):
    say('=' * 72)
    say('场景二（上）：首照成功后停在 34，换控制盒并签新零点，交班')
    say('=' * 72)
    cli = Cli(workdir)
    setup_case(cli)
    route = cli.apply('campaign-route', {'run': RUN, 'strategy': 'sweep', 'from_physical': 28},
                      narration='选定逐候选实拍策略，近邻顺序 28→34→10')['data']
    say(f'    └─ 路线腿: {[(l["move"], l["physical"], l["distance_ticks"], l["raw_current_epoch"]) for l in route["legs"]]}')
    cli.apply('campaign-choose', {'run': RUN, 'strategy': 'sweep', 'campaign': 'sweep-choice'},
              narration='归档逐槽扫描策略')
    cli.apply('move-plan', {'run': RUN, 'move': 'replay-cand-34', 'physical': 34, 'purpose': 'scan'},
              narration='计划近邻首槽 34：旧零点地址 raw=4')
    cli.apply('move-plan', {'run': RUN, 'move': 'replay-cand-10', 'physical': 10, 'purpose': 'scan'},
              narration='槽 10 命令只计划、不下发（剩余命令待续扫）')
    cli.apply('move-go', {'move': 'replay-cand-34', 'controller': 'box-old'},
              narration='下发 28→34：旧零点地址 raw=4')
    arr = cli.apply('move-arrive', {'move': 'replay-cand-34', 'gauge': 'position-head',
                                    'observed_raw': 4}, narration='独立读数确认到位 34')['data']
    say(f'    └─ 到位 physical={arr["physical"]} at_target={arr["at_target"]}')
    cli.apply('camera-set', {'camera': 'eye', 'ceiling': 200, 'minimum_pixels': 2,
                             'minimum_mean': [90, 1]})
    photo = cli.apply('camera-snap', {'run': RUN, 'move': 'replay-cand-34',
                                      'exposure': 'rs-photo-34', 'camera': 'eye',
                                      'marker': MARKER, 'physical': 34,
                                      'pixels': GOOD_PIXELS},
                      narration='首照：槽 34 拍到目标印记（真实照片入档）')['data']
    say(f'    └─ 首照 hit={photo["hit"]}；槽 10 仍是可能候选，不能任意认定唯一槽')
    partial = cli.apply('handover-deliver', {'run': RUN, 'handover': 'partial',
                                             'note': '交班时仅槽34有正照，槽10待扫'})['data']
    say(f'    └─ 交班范围: verdict={partial["verdict"]} confirmed={partial["confirmed_slots"]} '
        f'pending={partial["pending_slots"]}（如实反映可确认范围）')

    cli.apply('datum-set', {'epoch': 'box-b', 'anchor': 34, 'raw_at_anchor': 0,
                            'direction': -1, 'scale': 2, 'gauge': 'new-head',
                            'observed_physical': 34, 'observed_raw': 0,
                            'previous': 'box-old'},
              narration='车在已成功到位的槽 34 合法停住，换新控制盒并在当前位置签认新零点')
    old_addr = cli.apply('datum-point', {'epoch': 'box-b', 'raw': 52},
                         narration='核查旧地址数值 52 在新控制盒里的含义')['data']
    old_meaning = cli.apply('datum-point', {'epoch': 'box-old', 'raw': 52})['data']
    say(f'    └─ 旧地址 52：旧盒下=槽 {old_meaning["physical"]}（槽10）；'
        f'新盒下仍可执行但=槽 {old_addr["physical"]} —— 必须用当前基准重算')
    status = cli.apply('campaign-status', {'run': RUN},
                       narration='交班快照：已拍/待扫/当前基准')['data']
    say(f'    └─ 已实拍={status["photographed_slots"]} 待扫={status["pending_slots"]} '
        f'active_epoch={status["active_epoch"]} 下一建议={status["next"]}')
    result = {'scenario': 'resume-a', 'journal': str(cli.journal),
              'partial_verdict': partial['verdict'], 'confirmed': partial['confirmed_slots'],
              'pending': partial['pending_slots'], 'new_epoch': 'box-b',
              'old_address_52_under_new_box': old_addr['physical'],
              'next_move': status['next'][0]['move'],
              'next_raw': status['next'][0]['controller_target']}
    say('SCENARIO_RESULT ' + json.dumps(result, ensure_ascii=False))
    return result


def scenario_resume_b(workdir: Path):
    say('=' * 72)
    say('场景二（下）：新进程重新开机，读档核查进度，用新零点续扫槽 10 并交付')
    say('=' * 72)
    cli = Cli(workdir)
    status = cli.apply('campaign-status', {'run': RUN},
                       narration='新进程打开同一档案，核查哪些槽已拍完、哪些待扫')['data']
    say(f'    └─ 档案 {cli.journal}')
    say(f'    └─ 已实际拍完={status["photographed_slots"]}；仍待扫={status["pending_slots"]}；'
        f'当前基准={status["active_epoch"]}；车位置={status["current_physical"]}')
    retransmit = status['pending_slots'] == []
    if retransmit:
        say('    └─ 续扫此前已完成：本次是同一续扫动作的重传，所有固定身份去重，不得增账')
    else:
        assert status['photographed_slots'] == [34] and status['pending_slots'] == [10]

    stale = cli.apply('move-go', {'move': 'replay-cand-10', 'controller': 'box-b'},
                      expect_ok=False, narration='尝试在新盒下发旧基准计划的槽10命令')
    assert not stale['ok'] and 'older datum' in stale['error']

    plan = cli.apply('move-plan', {'run': RUN, 'move': 'replay-cand-10-box-b', 'physical': 10,
                                   'purpose': 'scan'},
                     narration='用当前基准 box-b 为待办槽 10 重建行车命令（即状态建议的身份）')['data']
    say(f'    └─ 新基准下槽 10 的原始步数地址={plan["controller_target"]}（旧盒为 52）')
    sent = cli.apply('move-go', {'move': 'replay-cand-10-box-b', 'controller': 'box-b'},
                     narration='新控制盒下发续扫指令')['data']
    arrived = cli.apply('move-arrive', {'move': 'replay-cand-10-box-b', 'gauge': 'new-head',
                                        'observed_raw': 48},
                        narration='独立读数头回报 raw=48')['data']
    say(f'    └─ sent_raw={sent["sent_raw"]}；到位 physical={arrived["physical"]} '
        f'at_target={arrived["at_target"]} distance={arrived["distance"]}')
    assert arrived['physical'] == 10 and arrived['at_target']

    second = cli.apply('camera-snap', {'run': RUN, 'move': 'replay-cand-10-box-b',
                                       'exposure': 'rs-photo-10', 'camera': 'eye',
                                       'marker': 'other-imprint', 'physical': 10,
                                       'pixels': OTHER_PIXELS},
                       narration='槽 10 独立实拍：读到的是另一种印记（非目标）')['data']
    say(f'    └─ 槽10照片 hit={second["hit"]} adequate={second["quality"]["adequate"]} '
        f'marker={second["marker"]}（合格负照，排除槽10）')
    final = cli.apply('handover-deliver', {'run': RUN, 'handover': 'final',
                                           'note': '跨进程续扫完成：槽34唯一确认'})['data']
    say(f'    └─ 最终交接: verdict={final["verdict"]} confirmed={final["confirmed_slots"]} '
        f'pending={final["pending_slots"]}')
    print_receipts(cli, 'rs-photo-34', 'replay-cand-34', 'final')
    # 槽10 的负照回执也可独立取回。
    neg = cli.apply('camera-receipt', {'exposure': 'rs-photo-10'})['data']
    cost = cli.apply('move-cost', {'run': RUN})['data']
    log = cli.apply('camera-log', {'run': RUN})['data']
    cursor = cli.check_cursor()
    say(f'    └─ 续扫累计行车 {cost["distance"]} 刻度（34→10 为 24，加上首段 6）；'
        f'累计曝光 {log["exposures"]} 次；档案游标 {cursor}')
    assert final['verdict'] == 'confirmed' and final['confirmed_slots'] == [34]
    assert cost['distance'] == 30 and log['exposures'] == 2 and neg['hit'] is False
    result = {'scenario': 'resume-b', 'journal': str(cli.journal),
              'verdict': final['verdict'], 'confirmed_slots': final['confirmed_slots'],
              'travel_ticks': cost['distance'], 'exposures': log['exposures'],
              'cursor': cursor, 'stale_plan_blocked': stale['error'],
              'photo_at_10_hit': neg['hit']}
    say('SCENARIO_RESULT ' + json.dumps(result, ensure_ascii=False))
    return result


def scenario_fault_address(workdir: Path):
    say('=' * 72)
    say('失手测试 A：行车地址失手 —— 指令地址正确，但独立到位读数落在槽 2')
    say('=' * 72)
    cli = Cli(workdir)
    setup_case(cli)
    cli.apply('camera-set', {'camera': 'eye', 'ceiling': 200, 'minimum_pixels': 2,
                             'minimum_mean': [90, 1]})
    cli.apply('move-plan', {'run': RUN, 'move': 'fa-c10', 'physical': 10, 'purpose': 'scan'},
              narration='计划槽 10，旧零点地址 raw=52')
    cli.apply('move-go', {'move': 'fa-c10', 'controller': 'box-old'},
              narration='下发地址 52')
    arrival = cli.apply('move-arrive', {'move': 'fa-c10', 'gauge': 'position-head',
                                        'observed_raw': 68},
                        narration='独立读数回报 raw=68（按旧零点换算=槽 2）')['data']
    say(f'    └─ 行车回执: planned=10 measured={arrival["physical"]} '
        f'at_target={arrival["at_target"]} distance={arrival["distance"]}')
    wire = cli.apply('move-wire-check', {'move': 'fa-c10'})['data']
    say(f'    └─ 地址核对: 线上目标={wire["wire_destination"]} command_matches='
        f'{wire["command_matches"]}；读数头停止位={wire["gauge_stop"]}')
    blocked = cli.apply(
        'camera-snap', {'run': RUN, 'move': 'fa-c10', 'exposure': 'fa-photo',
                        'camera': 'eye', 'marker': MARKER, 'physical': 10, 'pixels': GOOD_PIXELS},
        expect_ok=False, narration='试图把照片挂到未到位的槽 10 访问上')
    log = cli.apply('camera-log', {'run': RUN})['data']
    handover = cli.apply('handover-deliver', {'run': RUN, 'handover': 'fa-handover'})['data']
    say(f'    └─ 照片动作被拦: {blocked["error"]}')
    say(f'    └─ 实际归档曝光={log["exposures"]}；交接 verdict={handover["verdict"]} '
        f'confirmed={handover["confirmed_slots"]}；行车故障记录={handover["drive_faults"]}')
    assert not blocked['ok'] and 'positioning check' in blocked['error']
    assert log['exposures'] == 0
    assert handover['verdict'] != 'confirmed' and handover['drive_faults']
    result = {'scenario': 'fault-address', 'journal': str(cli.journal),
              'planned_slot': 10, 'measured_slot': arrival['physical'],
              'at_target': arrival['at_target'], 'command_matches_wire': wire['command_matches'],
              'photo_blocked': blocked['error'], 'exposures': log['exposures'],
              'handover_verdict': handover['verdict'],
              'drive_faults': handover['drive_faults']}
    say('SCENARIO_RESULT ' + json.dumps(result, ensure_ascii=False))
    return result


def scenario_fault_camera(workdir: Path):
    say('=' * 72)
    say('失手测试 B：相机槽位失手 —— 车确实到了 34，照片定位器却报槽 10')
    say('=' * 72)
    cli = Cli(workdir)
    setup_case(cli)
    cli.apply('camera-set', {'camera': 'eye', 'ceiling': 200, 'minimum_pixels': 2,
                             'minimum_mean': [90, 1]})
    cli.apply('move-plan', {'run': RUN, 'move': 'ok-c34', 'physical': 34, 'purpose': 'scan'})
    cli.apply('move-go', {'move': 'ok-c34', 'controller': 'box-old'})
    arrival = cli.apply('move-arrive', {'move': 'ok-c34', 'gauge': 'position-head',
                                        'observed_raw': 4}, narration='车正确到位槽 34')['data']
    assert arrival['at_target'] and arrival['physical'] == 34
    blocked = cli.apply('camera-snap', {'run': RUN, 'move': 'ok-c34', 'exposure': 'bad-slot',
                                        'camera': 'eye', 'marker': MARKER, 'physical': 10,
                                        'pixels': GOOD_PIXELS},
                        expect_ok=False, narration='相机回报绝对槽 10，与到达槽 34 不一致')
    log = cli.apply('camera-log', {'run': RUN})['data']
    handover = cli.apply('handover-deliver', {'run': RUN, 'handover': 'cam-fault'})['data']
    say(f'    └─ 相机回签被拦: {blocked["error"]}')
    say(f'    └─ 实际归档曝光={log["exposures"]}；交接 verdict={handover["verdict"]} '
        f'pending={handover["pending_slots"]}，不得把照片算到任何槽')
    assert not blocked['ok'] and 'image locator disagrees' in blocked['error']
    assert log['exposures'] == 0
    assert handover['verdict'] == 'in_progress' and handover['confirmed_slots'] == []
    result = {'scenario': 'fault-camera', 'journal': str(cli.journal),
              'arrived_slot': arrival['physical'], 'camera_claimed_slot': 10,
              'photo_blocked': blocked['error'], 'exposures': log['exposures'],
              'handover_verdict': handover['verdict'], 'pending': handover['pending_slots']}
    say('SCENARIO_RESULT ' + json.dumps(result, ensure_ascii=False))
    return result


SCENARIOS = {'delivery': scenario_delivery, 'resume-a': scenario_resume_a,
             'resume-b': scenario_resume_b, 'fault-address': scenario_fault_address,
             'fault-camera': scenario_fault_camera}


def run_all(workdir: Path):
    workdir.mkdir(parents=True, exist_ok=True)
    children = [('delivery', workdir / 'delivery'),
                ('resume-a', workdir / 'resume'),
                ('resume-b', workdir / 'resume'),
                ('fault-address', workdir / 'fault-address'),
                ('fault-camera', workdir / 'fault-camera')]
    summaries = []
    for name, target in children:
        say('\n' + '#' * 72)
        say(f'# 启动生产入口子进程: replay_campaign.py {name} --workdir {target}')
        say('#' * 72)
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), name,
                               '--workdir', str(target)], capture_output=True, text=True, timeout=120)
        print(proc.stdout, end='', flush=True)
        if proc.returncode != 0:
            print(proc.stderr, file=sys.stderr, flush=True)
            raise SystemExit(f'scenario {name} failed with rc={proc.returncode}')
        lines = [line for line in proc.stdout.splitlines() if line.startswith('SCENARIO_RESULT ')]
        if not lines:
            raise SystemExit(f'scenario {name} produced no result line')
        summaries.append(json.loads(lines[-1][len('SCENARIO_RESULT '):]))
    summary = {'workdir': str(workdir), 'scenarios': summaries}
    say('\nREPLAY_SUMMARY ' + json.dumps(summary, ensure_ascii=False))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description='ToothWatch 0..47 case production replay')
    parser.add_argument('scenario', choices=sorted(SCENARIOS) + ['all'])
    parser.add_argument('--workdir', help='directory for journals and request JSON files')
    args = parser.parse_args(argv)
    if args.scenario == 'all':
        workdir = Path(args.workdir) if args.workdir else Path(
            tempfile.mkdtemp(prefix='toothwatch-replay-'))
        summary = run_all(workdir)
        failed = [item['scenario'] for item in summary['scenarios']
                  if item.get('verdict') in ('phase_conflict',) or item.get('ok') is False]
        return 1 if failed else 0
    workdir = Path(args.workdir) if args.workdir else Path(
        tempfile.mkdtemp(prefix=f'toothwatch-{args.scenario}-'))
    SCENARIOS[args.scenario](workdir)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
