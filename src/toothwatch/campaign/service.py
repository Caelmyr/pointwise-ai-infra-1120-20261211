"""Campaign station: joint localization, route choice, progress and handover."""

from .handover import build_handover, read_handover
from .progress import build_route, campaign_status, choose_campaign
from .solve import tooth_locate

ACTIONS = {
    'tooth-locate': tooth_locate,
    'campaign-route': build_route,
    'campaign-choose': choose_campaign,
    'campaign-status': campaign_status,
    'handover-deliver': build_handover,
    'handover-read': read_handover,
}
WRITES = {'campaign-choose', 'handover-deliver'}
