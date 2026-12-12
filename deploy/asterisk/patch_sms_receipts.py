"""Expose final SIP MESSAGE responses for the gateway's tracked deliveries."""

from pathlib import Path


def replace_once(path: Path, old: str, new: str) -> None:
    source = path.read_text()
    if source.count(old) != 1:
        raise SystemExit(f"Unexpected SMS receipt patch anchor in {path}: {old!r}")
    path.write_text(source.replace(old, new, 1))


messaging = Path("res/res_pjsip_messaging.c")
replace_once(messaging, '#include "asterisk/message.h"', '#include "asterisk/message.h"\n#include "asterisk/manager.h"')
replace_once(
    messaging,
    "struct message_response_data {",
    "struct message_response_data {\n\tchar gateway_delivery_id[64];",
)
replace_once(
    messaging,
    "\t/* Check event type */\n\tif (e->body.tsx_state.type == PJSIP_EVENT_TIMER)",
    "\tif (resp_data->gateway_delivery_id[0]) {\n"
    "\t\tint code = e->body.tsx_state.type == PJSIP_EVENT_RX_MSG\n"
    "\t\t\t? e->body.tsx_state.tsx->status_code : 0;\n"
    '\t\tmanager_event(EVENT_FLAG_USER, "GatewaySMSDelivery",\n'
    '\t\t\t"DeliveryID: %s\\r\\nSIPCode: %d\\r\\n", resp_data->gateway_delivery_id, code);\n'
    "\t\tao2_ref(resp_data, -1);\n"
    "\t\treturn;\n"
    "\t}\n\n"
    "\t/* Check event type */\n\tif (e->body.tsx_state.type == PJSIP_EVENT_TIMER)",
)
replace_once(
    messaging,
    "\t/* Send with callback for redirect handling */",
    '\tconst char *delivery_id = ast_msg_get_var(mdata->msg, "X-EC20-Delivery-ID");\n'
    '\tif (delivery_id && *delivery_id && strlen(delivery_id) < sizeof(resp_data->gateway_delivery_id)\n'
    '\t\t&& strspn(delivery_id, "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567") == strlen(delivery_id)) {\n'
    "\t\tast_copy_string(resp_data->gateway_delivery_id, delivery_id, sizeof(resp_data->gateway_delivery_id));\n"
    "\t}\n\n"
    "\t/* Send with callback for redirect handling */",
)

# A timestamp prefix must not make an otherwise deliverable multipart SMS exceed
# the AMI header or MessageSend decoder limits.
replace_once(Path("main/manager.c"), "char inbuf[1025];", "char inbuf[16385];")
replace_once(Path("main/message.c"), "char base64decoded[1301]", "char base64decoded[8193]")
