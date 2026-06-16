/*
 * Copyright (C) 2026 Michael Wyraz <michael@wyraz.de>
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 *
 * 1. Redistributions of source code must retain the above copyright notice,
 *    this list of conditions and the following disclaimer.
 *
 * 2. Redistributions in binary form must reproduce the above copyright
 *    notice, this list of conditions and the following disclaimer in the
 *    documentation and/or other materials provided with the distribution.
 *
 * THIS SOFTWARE IS PROVIDED ``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES,
 * INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY
 * AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
 * AUTHOR BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY,
 * OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
 * SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
 * INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
 * CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
 * ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
 * POSSIBILITY OF SUCH DAMAGE.
 */

/*
 * Omada overview dashboard widget.
 * Shows device (AP/switch/gateway) online counts and the total client count.
 */

export default class OmadaOverview extends BaseWidget {
    constructor(config) {
        super(config);
    }

    getMarkup() {
        return $(`
            <div class="omada-overview">
                <table class="table table-condensed">
                    <tbody id="omada-overview-body">
                        <tr><td colspan="2"><i class="fa fa-spinner fa-spin"></i></td></tr>
                    </tbody>
                </table>
            </div>
        `);
    }

    async onWidgetTick() {
        let data;
        try {
            data = await this.ajaxCall('/api/omada/service/overview');
        } catch (e) {
            return;
        }

        const t = this.translations;
        if (!data || data.status !== 'ok') {
            const msg = (data && data.message) ? data.message : t.unavailable;
            $('#omada-overview-body').html(
                `<tr><td colspan="2"><a href="/ui/omada">${msg}</a></td></tr>`);
            return;
        }

        const line = (label, b) => {
            if (!b || b.total === 0) {
                return '';
            }
            const color = (b.online === b.total) ? 'text-success'
                : (b.online === 0 ? 'text-danger' : 'text-warning');
            return `<tr><td style="white-space:nowrap">${label}</td>`
                + `<td class="text-right" style="width:100%">`
                + `<span class="${color}">${b.online}</span> / ${b.total}</td></tr>`;
        };

        // point the widget's top-right breakout link at the Omada controller
        if (data.controller_url) {
            $(`#link-handle-${this.id} a`).attr('href', data.controller_url);
        }

        let html = '';
        html += line(t.aps, data.devices.ap);
        html += line(t.switches, data.devices.switch);
        html += line(t.gateways, data.devices.gateway);
        html += `<tr><td style="white-space:nowrap">${t.clients}</td>`
            + `<td class="text-right" style="width:100%">${data.clients}</td></tr>`;
        $('#omada-overview-body').html(html);
    }
}
