"""Compile and exercise patched CLCC completion and NO CARRIER handling.

Usage: python3 tests/quectel_hangup_regression.py /path/to/unpatched/driver
The source must be upstream commit 005f74f11a8bac5102e17a6d092136f20336f4db.
No modem, Asterisk instance, network, or real call is used.
"""
import argparse
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile


PRELUDE = r"""
#include <stdio.h>
#include <stdlib.h>
enum { CALL_STATE_ACTIVE, CALL_STATE_INCOMING, CALL_STATE_ALERTING };
struct cpvt { void *channel; };
struct pvt {
    int chansno, chan_count[3], clcc_seen, clcc_missing_once;
    struct cpvt *chans;
};
#define PVT_STATE(p, field) ((p)->field)
#define AST_LIST_FIRST(head) (*(head))
static struct cpvt *complete_poll(struct pvt *pvt) {
    struct cpvt *finished_call = NULL;
"""

CASES = r"""
    return finished_call;
}
#define CHECK(condition) do { if (!(condition)) { \
    fprintf(stderr, "failed line %d: %s\n", __LINE__, #condition); exit(1); \
} } while (0)
static struct pvt call(struct cpvt *channel, int state) {
    struct pvt p = { .chansno = 1, .chans = channel };
    p.chan_count[state] = 1;
    return p;
}
int main(void) {
    struct cpvt channel = { .channel = &channel };
    struct pvt p;
    /* Caller cancels before answer, with no usable release notification. */
    p = call(&channel, CALL_STATE_INCOMING);
    CHECK(complete_poll(&p) == NULL);
    CHECK(complete_poll(&p) == &channel);
    /* Existing connected-call recovery must continue working. */
    p = call(&channel, CALL_STATE_ACTIVE);
    CHECK(complete_poll(&p) == NULL);
    CHECK(complete_poll(&p) == &channel);
    /* A single transient empty result cannot cancel an incoming call. */
    p = call(&channel, CALL_STATE_INCOMING);
    CHECK(complete_poll(&p) == NULL);
    p.clcc_seen = 1;
    CHECK(complete_poll(&p) == NULL);
    p.clcc_seen = 0;
    CHECK(complete_poll(&p) == NULL);
    CHECK(complete_poll(&p) == &channel);
    /* Present or unparseable CLCC rows set clcc_seen and cannot prove idle. */
    for (int state = CALL_STATE_ACTIVE; state <= CALL_STATE_INCOMING; state++) {
        p = call(&channel, state);
        p.clcc_seen = 1;
        CHECK(complete_poll(&p) == NULL);
        CHECK(complete_poll(&p) == NULL);
        CHECK(p.clcc_missing_once == 0);
    }
    /* Do not release a dial-in-progress or multiple calls. */
    p = call(&channel, CALL_STATE_ALERTING);
    CHECK(complete_poll(&p) == NULL);
    CHECK(complete_poll(&p) == NULL);
    p = call(&channel, CALL_STATE_INCOMING);
    p.chansno = 2;
    CHECK(complete_poll(&p) == NULL);
    CHECK(complete_poll(&p) == NULL);
    p = call(&channel, CALL_STATE_INCOMING);
    channel.channel = NULL;
    CHECK(complete_poll(&p) == NULL);
    CHECK(complete_poll(&p) == &channel);
    p = call(NULL, CALL_STATE_INCOMING);
    CHECK(complete_poll(&p) == NULL);
    puts("CLCC hangup regression passed: ringing cancel, active hangup, transient/invalid rows, and safety guards");
}
"""

FAST_PRELUDE = r"""
#include <stdio.h>
#include <stdlib.h>
enum { CALL_STATE_ACTIVE, CALL_STATE_INCOMING, CALL_STATE_RELEASED };
enum { CALL_DIR_OUTGOING, CALL_DIR_INCOMING };
enum { LOG_WARNING, LOG_NOTICE };
struct pvt;
struct cpvt { void *channel; int state, dir; struct pvt *pvt; };
struct pvt {
    int initialized, chansno, chan_count[3];
    int clcc_missing_once, residual_call, clcc_pending;
    struct cpvt *chans;
};
#define PVT_STATE(p, field) ((p)->field)
#define AST_LIST_FIRST(head) (*(head))
#define PVT_ID(p) ((void)(p), "simulated-modem")
static int releases, queries;
static void ast_log(int level, const char *message, ...) {
    (void)level; (void)message;
}
void change_channel_state(struct cpvt *cpvt, unsigned state, int cause) {
    (void)cause;
    releases++;
    cpvt->pvt->chan_count[cpvt->state]--;
    cpvt->state = state;
    cpvt->channel = NULL;
    cpvt->pvt->chansno = 0;
    cpvt->pvt->chans = NULL;
}
void request_clcc(struct pvt *pvt) {
    queries++;
    pvt->clcc_pending = 1;
}
static int no_carrier(struct pvt *pvt) {
"""

FAST_CASES = r"""
}
#define CHECK(condition) do { if (!(condition)) { \
    fprintf(stderr, "failed line %d: %s\n", __LINE__, #condition); exit(1); \
} } while (0)
static struct pvt incoming(struct cpvt *cpvt) {
    struct pvt p = { .initialized = 1, .chansno = 1, .chans = cpvt,
        .clcc_missing_once = 1, .residual_call = 1 };
    p.chan_count[CALL_STATE_INCOMING] = 1;
    *cpvt = (struct cpvt){ .channel = cpvt, .state = CALL_STATE_INCOMING,
        .dir = CALL_DIR_INCOMING };
    releases = queries = 0;
    return p;
}
int main(void) {
    struct cpvt cpvt;
    struct pvt p = incoming(&cpvt);
    cpvt.pvt = &p;
    CHECK(no_carrier(&p) == 0);
    CHECK(releases == 1 && cpvt.state == CALL_STATE_RELEASED);
    CHECK(p.clcc_missing_once == 0 && p.residual_call == 0);
    CHECK(queries == 1 && p.clcc_pending == 1);
    /* Duplicate terminal notifications must not release or query twice. */
    CHECK(no_carrier(&p) == 0);
    CHECK(releases == 1 && queries == 1);
    /* An offline SIP endpoint may have destroyed its Asterisk channel already. */
    p = incoming(&cpvt); cpvt.pvt = &p; cpvt.channel = NULL;
    CHECK(no_carrier(&p) == 0);
    CHECK(releases == 1 && queries == 1 && p.chansno == 0);
    for (int guard = 0; guard < 7; guard++) {
        if (guard == 2) continue;
        p = incoming(&cpvt); cpvt.pvt = &p;
        switch (guard) {
        case 0: p.initialized = 0; break;
        case 1: p.chansno = 2; break;
        case 2: cpvt.channel = NULL; break;
        case 3: cpvt.dir = CALL_DIR_OUTGOING; break;
        case 4: cpvt.state = CALL_STATE_ACTIVE; break;
        case 5: p.chan_count[CALL_STATE_INCOMING] = 0; break;
        case 6: p.chans = NULL; break;
        }
        CHECK(no_carrier(&p) == 0);
        CHECK(releases == 0 && queries == 0);
    }
    /* An in-flight query cannot delay cancel or make the line ready early. */
    p = incoming(&cpvt); cpvt.pvt = &p; p.clcc_pending = 1;
    CHECK(no_carrier(&p) == 0);
    CHECK(releases == 1 && queries == 1 && p.clcc_pending == 1);
    puts("NO CARRIER fast-cancel regression passed: immediate incoming release, duplicate/unsafe-state guards, and fresh readiness query");
}
"""

RETRY_PRELUDE = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
enum { CMD_AT_CVOICE, CMD_AT_CVOICE2, LOG_NOTICE };
typedef struct { int cmd; const char *data; } at_queue_cmd_t;
struct pvt {
    int initialized, has_voice, is_simcom, chansno, sys_chan;
    unsigned voice_retry_ticks, voice_retry_attempts;
};
static int queued, inserts, fail_insert;
static const at_queue_cmd_t *at_queue_head_cmd(struct pvt *p) {
    (void)p; return queued ? (const at_queue_cmd_t *)1 : NULL;
}
#define ATQ_CMD_DECLARE_ST(cmd, data) { cmd, data }
#define PVT_STATE(p, field) ((p)->field)
#define PVT_ID(p) ((void)(p), "test")
#define ITEMS_OF(a) (sizeof(a) / sizeof((a)[0]))
#define ast_log(...) ((void)0)
#define ast_debug(...) ((void)0)
#define CHECK(c) do { if (!(c)) { fprintf(stderr, "failed %d: %s\n", __LINE__, #c); exit(1); } } while (0)
static int at_queue_insert_const(int *p, const at_queue_cmd_t *q, unsigned count, int priority) {
    (void)p; (void)priority;
    CHECK(count == 2);
    CHECK(q[0].cmd == CMD_AT_CVOICE && strcmp(q[0].data, "AT+QPCMV?\r") == 0);
    CHECK(q[1].cmd == CMD_AT_CVOICE2 && strcmp(q[1].data, "AT+CPCMREG?\r") == 0);
    ++inserts; queued = 1; return fail_insert;
}
"""

RETRY_CASES = r"""
int main(void) {
    struct pvt p = { .initialized = 1 };
    for (int i = 0; i < 4; i++) CHECK(retry_voice_probe(&p) == 0);
    CHECK(inserts == 0 && !p.has_voice);
    CHECK(retry_voice_probe(&p) == 1 && inserts == 1 && !p.has_voice);
    for (int i = 0; i < 10; i++) CHECK(retry_voice_probe(&p) == 0);
    CHECK(inserts == 1); /* No duplicate while queued. */
    queued = 0; probe_ok(&p);
    for (int i = 0; i < 20; i++) CHECK(retry_voice_probe(&p) == 0);
    CHECK(inserts == 1 && p.has_voice && !p.is_simcom);
    p.has_voice = 0;
    for (int attempt = 0; attempt < 2; attempt++) {
        for (int i = 0; i < 4; i++) CHECK(retry_voice_probe(&p) == 0);
        CHECK(retry_voice_probe(&p) == 1); queued = 0;
    }
    CHECK(inserts == 3);
    for (int i = 0; i < 50; i++) CHECK(retry_voice_probe(&p) == 0);
    CHECK(!p.has_voice && inserts == 3); /* Permanent failure is not forced to Yes. */
    p.voice_retry_attempts = p.voice_retry_ticks = 0;
    p.chansno = 1;
    for (int i = 0; i < 10; i++) CHECK(retry_voice_probe(&p) == 0);
    CHECK(!p.voice_retry_ticks); /* Never probe during a call. */
    p.chansno = 0; p.initialized = 0;
    CHECK(retry_voice_probe(&p) == 0 && !p.voice_retry_ticks);
    p.initialized = 1; fail_insert = 1;
    for (int i = 0; i < 4; i++) CHECK(retry_voice_probe(&p) == 0);
    CHECK(retry_voice_probe(&p) == -1);
    puts("Voice probe regression passed: transient recovery, bounded permanent failure, busy/queue guards");
}
"""

ACK_PRELUDE = r"""
#include <stdio.h>
#include <stdlib.h>
struct cpvt { void *channel; };
struct pvt { struct cpvt sys_chan; int chansno, clcc_pending, residual_call, clcc_missing_once; };
struct task { struct cpvt *cpvt; };
#define PVT_STATE(p, field) ((p)->field)
#define CHECK(c) do { if (!(c)) { fprintf(stderr, "failed %d: %s\n", __LINE__, #c); exit(1); } } while (0)
static struct cpvt *ack(struct pvt *pvt, struct task *task) {
    struct cpvt *finished_call = NULL;
"""

ACK_CASES = r"""
    return finished_call;
}
int main(void) {
    struct cpvt cpvt = {0}; struct task task = { &cpvt };
    struct pvt p = { .chansno = 1, .clcc_missing_once = 1 };
    CHECK(ack(&p, &task) == &cpvt);
    CHECK(p.clcc_pending && p.residual_call && !p.clcc_missing_once);
    /* A fresh CLCC must still confirm modem readiness before another dial. */
    cpvt.channel = &cpvt;
    CHECK(ack(&p, &task) == NULL);
    cpvt.channel = NULL; p.chansno = 2;
    CHECK(ack(&p, &task) == NULL);
    p.chansno = 1; task.cpvt = &p.sys_chan;
    CHECK(ack(&p, &task) == NULL);
    puts("Acknowledged hangup regression passed: orphan cleanup and live/system/multi-call guards");
}
"""


def compile_and_run(root, name, source):
    harness = root / (name + ".c")
    harness.write_text(source)
    binary = root / name
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(harness), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver_source", type=pathlib.Path)
    parser.add_argument("--patch", type=pathlib.Path,
                        default=pathlib.Path(__file__).resolve().parents[1] / "deploy/asterisk/patch_quectel.py")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        root = pathlib.Path(directory)
        for name in ("chan_quectel.h", "at_response.c", "at_queue.c", "chan_quectel.c", "channel.c"):
            shutil.copyfile(args.driver_source / name, root / name)
        subprocess.run([sys.executable, str(args.patch), str(root)], check=True)
        response = (root / "at_response.c").read_text()
        urc = response.split('char urc_port[16];', 1)[1].split('ast_verb(1,', 1)[0]
        compile_and_run(root, "urc-port", r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
static char reported[16];
#define PVT_ID(p) "quectel0"
#define manager_event_message(event, device, port) strcpy(reported, port)
static void parse(const char *str) {
    char urc_port[16];
''' + urc + r'''
}
int main(void) {
    parse("+QURCCFG: \"urcport\",\"usbat\"");
    assert(strcmp(reported, "usbat") == 0);
    parse("+QURCCFG: \"urcport\",\"uart1\"");
    assert(strcmp(reported, "uart1") == 0);
    parse("+QURCCFG: \"urcport\",\"usbmodem\"");
    assert(strcmp(reported, "usbmodem") == 0);
    reported[0] = 0;
    parse("ERROR");
    parse("+QURCCFG: \"urcport\",\"usbat");
    parse("+QURCCFG: \"urcport\",\"aaaaaaaaaaaaaaaaaaaa\"");
    assert(reported[0] == 0);
    puts("URC port reporting regression passed");
}
''')
        handler = response.split("static int at_response_ok (", 1)[1].split("\nstatic ", 1)[0]
        match = re.search(r"/\* Recover a missed remote hangup.*?\*/(.*?)pvt->residual_call = pvt->clcc_seen;", handler, re.S)
        if not match:
            raise AssertionError("Cannot locate the actual successful-CLCC recovery block")
        compile_and_run(root, "hangup", PRELUDE + match.group(1) + CASES)
        terminal = response.split("case RES_NO_CARRIER:", 1)[1].split("case RES_CPIN:", 1)[0]
        compile_and_run(root, "fast-cancel", FAST_PRELUDE + terminal + FAST_CASES)
        cleanup = handler.split("/* Release an orphan only after its modem hangup was acknowledged. */", 1)[1].split("/* End acknowledged hangup cleanup. */", 1)[0]
        compile_and_run(root, "acknowledged-hangup", ACK_PRELUDE + cleanup + ACK_CASES)
        core = (root / "chan_quectel.c").read_text()
        helper = "static int retry_voice_probe(" + core.split("static int retry_voice_probe(", 1)[1].split("/* End voice retry helper. */", 1)[0]
        success = handler.split("case CMD_AT_CVOICE:", 1)[1].split("case CMD_AT_CVOICE2:", 1)[0].rsplit("break;", 1)[0]
        compile_and_run(root, "voice-retry", RETRY_PRELUDE + helper + "\nstatic void probe_ok(struct pvt *pvt) {" + success + "}\n" + RETRY_CASES)


if __name__ == "__main__":
    main()
