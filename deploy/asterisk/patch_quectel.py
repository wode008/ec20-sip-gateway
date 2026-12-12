#!/usr/bin/env python3
"""Patch chan_quectel to include modem-reported calls in its busy state."""

from pathlib import Path
import re
import sys


def replace_once(path: Path, old: str, new: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"expected one patch anchor in {path}: {old!r}; found {count}")
    path.write_text(source.replace(old, new, 1))


def main() -> None:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    header = root / "chan_quectel.h"
    response = root / "at_response.c"
    queue = root / "at_queue.c"
    core = root / "chan_quectel.c"
    channel = root / "channel.c"

    source = header.read_text()
    matches = [line for line in source.splitlines() if re.search(r"\bcwaiting\b", line) and ";" in line]
    if len(matches) != 1:
        raise SystemExit(f"expected one chan_quectel cwaiting state field, found {len(matches)}")
    line = matches[0]
    indent = line[: len(line) - len(line.lstrip())]
    fields = "\n".join(
        (
            indent + "unsigned int residual_call:1; /*!< modem-reported call not tracked by Asterisk */",
            indent + "unsigned int clcc_seen:1; /*!< voice call seen in the current CLCC response */",
            indent + "unsigned int clcc_pending:1; /*!< wait for a complete modem call-list response */",
            indent + "unsigned int clcc_missing_once:1; /*!< one successful poll without the active call */",
            indent + "unsigned int voice_retry_ticks; /*!< idle waits since last voice probe */",
            indent + "unsigned int voice_retry_attempts; /*!< bounded retries per device connection */",
        )
    )
    header.write_text(source.replace(line, line + "\n" + fields, 1))
    replace_once(
        response,
        '\t\tif(ecmd && ecmd->cmd == CMD_USER) {',
        '\t\tif(ecmd && ecmd->cmd == CMD_USER) {\n'
        '            char urc_port[16];\n'
        '            int urc_end = 0;\n'
        '            if (sscanf(str, "+QURCCFG: \\"urcport\\",\\"%15[a-z0-9]\\"%n", urc_port, &urc_end) == 1 && urc_end > 0)\n'
        '                manager_event_message("QuectelURCPort", PVT_ID(pvt), urc_port);'
    )
    source = response.read_text()
    request_marker = "static void request_clcc(struct pvt* pvt)\n{\n\tif (at_enqueue_clcc"
    count = source.count(request_marker)
    if count < 1:
        raise SystemExit("could not find chan_quectel CLCC request helper")
    response.write_text(
        source.replace(
            request_marker,
            "static void request_clcc(struct pvt* pvt)\n{\n"
            "\tpvt->clcc_pending = 1;\n\tif (at_enqueue_clcc",
        )
    )
    source = response.read_text()
    init_state_pattern = r"(?m)^(\s*)pvt->initialized = 1;"
    source, count = re.subn(init_state_pattern, r"\1pvt->clcc_pending = 1;\n\1pvt->initialized = 1;", source)
    if count < 1:
        raise SystemExit("could not find chan_quectel initialized state assignment")
    response.write_text(source)
    replace_once(
        queue,
        "\t\t\tfail = at_write(pvt, cmd->data, cmd->length);",
        "\t\t\tif (cmd->cmd == CMD_AT_CLCC)\n"
        "\t\t\t\tpvt->clcc_seen = 0;\n"
        "\t\t\tfail = at_write(pvt, cmd->data, cmd->length);",
    )
    replace_once(
        response,
        "static int at_response_ok (struct pvt* pvt, at_res_t res)\n{",
        "static int at_response_ok (struct pvt* pvt, at_res_t res)\n{\n"
        "\tstruct cpvt *finished_call = NULL;",
    )
    replace_once(
        response,
        "\t\t\tcase CMD_AT_CLCC:\n\t\t\tcase CMD_AT_CLIR:",
        "\t\t\tcase CMD_AT_CLCC:\n"
        "\t\t\t\t/* The hangup task runs CLCC only after the hangup succeeds. */\n"
        "\t\t\t\tif (!pvt->clcc_seen &&\n"
        "\t\t\t\t    (task->cmds[0].cmd == CMD_AT_CHUP || task->cmds[0].cmd == CMD_AT_CHLD_1x) &&\n"
        "\t\t\t\t    task->cpvt != &pvt->sys_chan && !task->cpvt->channel &&\n"
        "\t\t\t\t    PVT_STATE(pvt, chansno) == 1) {\n"
        "\t\t\t\t\tpvt->dialing = 0;\n"
        "\t\t\t\t\tfinished_call = task->cpvt;\n"
        "\t\t\t\t}\n"
        "\t\t\t\t/* Recover a missed remote hangup using two complete idle polls. */\n"
        "\t\t\t\tif (!pvt->clcc_seen && PVT_STATE(pvt, chansno) == 1 &&\n"
        "\t\t\t\t    (PVT_STATE(pvt, chan_count[CALL_STATE_ACTIVE]) == 1 ||\n"
        "\t\t\t\t     PVT_STATE(pvt, chan_count[CALL_STATE_INCOMING]) == 1) &&\n"
        "\t\t\t\t    AST_LIST_FIRST(&pvt->chans)) {\n"
        "\t\t\t\t\tif (pvt->clcc_missing_once)\n"
        "\t\t\t\t\t\tfinished_call = AST_LIST_FIRST(&pvt->chans);\n"
        "\t\t\t\t\tpvt->clcc_missing_once = !finished_call;\n"
        "\t\t\t\t} else {\n"
        "\t\t\t\t\tpvt->clcc_missing_once = 0;\n"
        "\t\t\t\t}\n"
        "\t\t\t\tpvt->residual_call = pvt->clcc_seen;\n"
        "\t\t\t\tpvt->clcc_seen = 0;\n"
        "\t\t\t\tpvt->clcc_pending = 0;\n"
        "\t\t\tcase CMD_AT_CLIR:",
    )
    source = response.read_text()
    before, start, rest = source.partition("static int at_response_ok (")
    ok_handler, end, after = rest.partition("\nstatic ")
    result = "\t\tat_queue_handle_result (pvt, res);\n\t}\n\telse"
    if not start or not end or ok_handler.count(result) != 1:
        raise SystemExit("could not find chan_quectel OK handler queue completion")
    ok_handler = ok_handler.replace(
        result,
        "\t\tat_queue_handle_result (pvt, res);\n"
        "\t\tif (finished_call)\n"
        "\t\t\tchange_channel_state(finished_call, CALL_STATE_RELEASED, 0);\n"
        "\t}\n\telse",
    )
    response.write_text(before + start + ok_handler + end + after)
    replace_once(
        response,
        "\t\tAST_LIST_TRAVERSE(&pvt->chans, cpvt, entry)\n\t\t{\n"
        "\t\t\tif(!CPVT_TEST_FLAG(cpvt, CALL_FLAG_ALIVE))\n"
        "\t\t\t\tchange_channel_state(cpvt, CALL_STATE_RELEASED, 0);\n\t\t}",
        "\t\tAST_LIST_TRAVERSE_SAFE_BEGIN(&pvt->chans, cpvt, entry) {\n"
        "\t\t\tif(!CPVT_TEST_FLAG(cpvt, CALL_FLAG_ALIVE))\n"
        "\t\t\t\tchange_channel_state(cpvt, CALL_STATE_RELEASED, 0);\n"
        "\t\t}\n\t\tAST_LIST_TRAVERSE_SAFE_END;",
    )
    no_carrier = '\t\t\t\tast_log (LOG_WARNING, "[%s] Receive NO CARRIER\\n", PVT_ID(pvt));'
    replace_once(
        response,
        no_carrier,
        no_carrier + "\n"
        "\t\t\t\t/* A terminal modem event can cancel one unanswered incoming call immediately. */\n"
        "\t\t\t\tif (pvt->initialized && PVT_STATE(pvt, chansno) == 1 &&\n"
        "\t\t\t\t    PVT_STATE(pvt, chan_count[CALL_STATE_INCOMING]) == 1) {\n"
        "\t\t\t\t\tstruct cpvt *incoming = AST_LIST_FIRST(&pvt->chans);\n"
        "\t\t\t\t\tif (incoming &&\n"
        "\t\t\t\t\t    incoming->dir == CALL_DIR_INCOMING &&\n"
        "\t\t\t\t\t    incoming->state == CALL_STATE_INCOMING) {\n"
        "\t\t\t\t\t\tpvt->clcc_missing_once = 0;\n"
        "\t\t\t\t\t\tpvt->residual_call = 0;\n"
        "\t\t\t\t\t\tast_log(LOG_NOTICE, \"[%s] Cancel unanswered incoming call on NO CARRIER\\n\", PVT_ID(pvt));\n"
        "\t\t\t\t\t\tchange_channel_state(incoming, CALL_STATE_RELEASED, 0);\n"
        "\t\t\t\t\t\t/* Recheck readiness after release; do not reuse an older CLCC result. */\n"
        "\t\t\t\t\t\trequest_clcc(pvt);\n"
        "\t\t\t\t\t}\n"
        "\t\t\t\t}",
    )
    replace_once(
        response,
        '\t\t\t\tast_debug (1, "[%s] Successful hangup for call idx %d\\n", PVT_ID(pvt), task->cpvt->call_idx);',
        '\t\t\t\tast_debug (1, "[%s] Successful hangup for call idx %d\\n", PVT_ID(pvt), task->cpvt->call_idx);\n'
        "\t\t\t\t/* Release an orphan only after its modem hangup was acknowledged. */\n"
        "\t\t\t\tif (task->cpvt != &pvt->sys_chan && !task->cpvt->channel &&\n"
        "\t\t\t\t    PVT_STATE(pvt, chansno) == 1) {\n"
        "\t\t\t\t\tfinished_call = task->cpvt;\n"
        "\t\t\t\t\tpvt->clcc_pending = 1;\n"
        "\t\t\t\t\tpvt->residual_call = 1;\n"
        "\t\t\t\t\tpvt->clcc_missing_once = 0;\n"
        "\t\t\t\t}\n"
        "\t\t\t\t/* End acknowledged hangup cleanup. */",
    )
    replace_once(
        core,
        "\t\tpvt->has_voice = 0;",
        "\t\tpvt->has_voice = 0;\n\t\tpvt->voice_retry_ticks = 0;\n\t\tpvt->voice_retry_attempts = 0;",
    )
    source = core.read_text()
    monitor = source.index("static void* do_monitor_phone")
    retry_helper = '''/* Retry a transient voice-capability failure only while completely idle. */
static int retry_voice_probe(struct pvt *pvt)
{
    static const at_queue_cmd_t probes[] = {
        ATQ_CMD_DECLARE_ST(CMD_AT_CVOICE, "AT+QPCMV?\\r"),
        ATQ_CMD_DECLARE_ST(CMD_AT_CVOICE2, "AT+CPCMREG?\\r"),
    };
    if (!pvt->initialized || pvt->has_voice || PVT_STATE(pvt, chansno) ||
        at_queue_head_cmd(pvt) || pvt->voice_retry_attempts >= 3)
        return 0;
    if (++pvt->voice_retry_ticks < 5)
        return 0;
    pvt->voice_retry_ticks = 0;
    ++pvt->voice_retry_attempts;
    ast_log(LOG_NOTICE, "[%s] Retrying voice capability probe (%u/3)\\n",
            PVT_ID(pvt), pvt->voice_retry_attempts);
    if (at_queue_insert_const(&pvt->sys_chan, probes, ITEMS_OF(probes), 0))
        return -1;
    return 1;
}
/* End voice retry helper. */

'''
    core.write_text(source[:monitor] + retry_helper + source[monitor:])
    replace_once(
        response,
        "\t\t\t\tast_log (LOG_ERROR, \"[%s] can't parse CLCC line '%s'\\n\", PVT_ID(pvt), str);",
        "\t\t\t\tpvt->clcc_seen = 1; /* An unreadable row cannot establish idle. */\n"
        "\t\t\t\tast_log (LOG_ERROR, \"[%s] can't parse CLCC line '%s'\\n\", PVT_ID(pvt), str);",
    )
    replace_once(
        response,
        "\t\t\t\tif(mode == CLCC_CALL_TYPE_VOICE && state <= CALL_STATE_WAITING)\n\t\t\t\t{",
        "\t\t\t\tif(mode == CLCC_CALL_TYPE_VOICE && state <= CALL_STATE_WAITING)\n"
        "\t\t\t\t{\n\t\t\t\t\tpvt->clcc_seen = 1;",
    )
    replace_once(
        response,
        "\t\t\t\t\tcpvt = pvt_find_cpvt(pvt, call_idx);\n\t\t\t\t\tif(cpvt)",
        "\t\t\t\t\tcpvt = pvt_find_cpvt(pvt, call_idx);\n"
        "\t\t\t\t\t/* A single pending dial can lack its ^DSCI origin notification. */\n"
        "\t\t\t\t\tif (!cpvt && dir == CALL_DIR_OUTGOING &&\n"
        "\t\t\t\t\t    call_idx >= MIN_CALL_IDX && call_idx <= MAX_CALL_IDX &&\n"
        "\t\t\t\t\t    PVT_STATE(pvt, chansno) == 1 && pvt->last_dialed_cpvt &&\n"
        "\t\t\t\t\t    pvt->last_dialed_cpvt->channel &&\n"
        "\t\t\t\t\t    pvt->last_dialed_cpvt->state == CALL_STATE_INIT) {\n"
        "\t\t\t\t\t\tcpvt = pvt->last_dialed_cpvt;\n"
        "\t\t\t\t\t\tpvt->last_dialed_cpvt = NULL;\n"
        "\t\t\t\t\t\tcpvt->call_idx = call_idx;\n"
        "\t\t\t\t\t}\n"
        "\t\t\t\t\tif(cpvt)",
    )
    init_marker = '\t\t\t\t\tmanager_event_device_status(PVT_ID(pvt), "Initialize");'
    source = response.read_text()
    count = source.count(init_marker)
    if count < 1:
        raise SystemExit("could not find chan_quectel initialization completion marker")
    response.write_text(source.replace(init_marker, init_marker + "\n\t\t\t\t\trequest_clcc(pvt);"))
    replace_once(
        core,
        "if(pvt->ring || pvt->cwaiting || pvt->dialing)",
        "if(!pvt->initialized || pvt->ring || pvt->cwaiting || pvt->dialing || pvt->residual_call || pvt->clcc_pending)",
    )
    replace_once(
        core,
        "\t\t\tt = pvt->timeout;",
        "\t\t\tt = pvt->initialized && (pvt->dialing ||\n"
        "\t\t\t    PVT_STATE(pvt, chan_count[CALL_STATE_INCOMING]) ||\n"
        "\t\t\t    PVT_STATE(pvt, chan_count[CALL_STATE_ACTIVE]) ||\n"
        "\t\t\t    (!pvt->has_voice && pvt->voice_retry_attempts < 3)) ? 1000 : pvt->timeout;",
    )
    replace_once(
        core,
        "\t\t\t\tast_log (LOG_ERROR, \"[%s] timedout while waiting",
        "\t\t\t\t/* A command may have arrived during the idle wait. */\n"
        "\t\t\t\tif (at_queue_timeout(pvt) > 0) {\n"
        "\t\t\t\t\tast_mutex_unlock(&pvt->lock);\n"
        "\t\t\t\t\tcontinue;\n"
        "\t\t\t\t}\n"
        "\t\t\t\tast_log (LOG_ERROR, \"[%s] timedout while waiting",
    )
    replace_once(
        core,
        "\t\t\tat_enqueue_ping(&pvt->sys_chan);",
        "\t\t\tint voice_retry = retry_voice_probe(pvt);\n"
        "\t\t\tif (voice_retry < 0)\n\t\t\t\tgoto e_cleanup;\n"
        "\t\t\tif (voice_retry > 0) {\n\t\t\t\tast_mutex_unlock(&pvt->lock);\n\t\t\t\tcontinue;\n\t\t\t}\n"
        "\t\t\tif (pvt->initialized && (pvt->dialing ||\n"
        "\t\t\t    PVT_STATE(pvt, chan_count[CALL_STATE_INCOMING]) ||\n"
        "\t\t\t    PVT_STATE(pvt, chan_count[CALL_STATE_ACTIVE])))\n"
        "\t\t\t\tat_enqueue_clcc(&pvt->sys_chan);\n"
        "\t\t\telse\n"
        "\t\t\t\tat_enqueue_ping(&pvt->sys_chan);",
    )
    replace_once(
        channel,
        "\t\t\t\tcase CALL_STATE_ACTIVE:\n\t\t\t\t\tactivate_call(cpvt);",
        "\t\t\t\tcase CALL_STATE_ACTIVE:\n"
        "\t\t\t\t\tpvt->clcc_missing_once = 0;\n"
        "\t\t\t\t\tactivate_call(cpvt);",
    )


if __name__ == "__main__":
    main()
