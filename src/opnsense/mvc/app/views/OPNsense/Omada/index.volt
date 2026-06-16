<script>
    'use strict';

    function omadaReadForm() {
        return {
            'controller_url': $("#omada\\.general\\.controller_url").val(),
            'verify_tls': $("#omada\\.general\\.verify_tls").is(':checked') ? '1' : '0',
            'omadac_id': $("#omada\\.general\\.omadac_id").val(),
            'client_id': $("#omada\\.general\\.client_id").val(),
            'client_secret': $("#omada\\.general\\.client_secret").val()
        };
    }

    function omadaStatus(msg, kind) {
        var el = $("#omada_status");
        el.removeClass("text-success text-danger text-muted");
        el.addClass(kind === 'ok' ? "text-success" : (kind === 'err' ? "text-danger" : "text-muted"));
        el.html(msg);
    }

    // append a button into an input-group directly behind the given field
    function omadaInlineButton(fieldId, btnId, label, title, handler) {
        var inp = $("#" + fieldId.replace(/\./g, '\\.'));
        inp.wrap('<div class="input-group"></div>');
        $('<span class="input-group-btn">' +
            '<button id="' + btnId + '" class="btn btn-default" type="button" title="' + title + '">' +
            '<i class="fa fa-search"></i> ' + label + '</button></span>').insertAfter(inp);
        $("#" + btnId).click(handler);
    }

    function omadaSelectSite(id, name) {
        $("#omada\\.general\\.site_id").val(id);
        $("#omada\\.general\\.site_name").val(name);
        $(".omada-site-link").removeClass("label label-primary");
        $('.omada-site-link[data-id="' + id + '"]').addClass("label label-primary");
    }

    function omadaProbe() {
        omadaStatus("{{ lang._('Testing controller...') }}", 'muted');
        $("#probeAct").prop('disabled', true);
        ajaxCall("/api/omada/service/probe", omadaReadForm(), function (data, status) {
            $("#probeAct").prop('disabled', false);
            if (data && data.status === 'ok') {
                $("#omada\\.general\\.omadac_id").val(data.omadac_id);
                var msg = "{{ lang._('Controller reachable. Type:') }} " + (data.controller_type || '?') +
                    ", {{ lang._('version') }} " + (data.controller_version || '?');
                if (data.base_url) {
                    $("#omada\\.general\\.controller_url").val(data.base_url);
                    if (data.redirected) {
                        msg += " &mdash; {{ lang._('URL corrected to') }} " + data.base_url;
                    }
                }
                omadaStatus(msg, 'ok');
            } else {
                omadaStatus("{{ lang._('Test failed:') }} " + (data ? data.message : 'unknown'), 'err');
            }
        });
    }

    function omadaLoadSites() {
        // save first (credentials are read from the stored config, never passed
        // on the command line), then list the sites
        omadaStatus("{{ lang._('Saving and loading sites...') }}", 'muted');
        $("#sitesAct").prop('disabled', true);
        saveFormToEndpoint('/api/omada/settings/set', 'frm_GeneralSettings', function () {
            omadaFetchSites();
        }, true);
    }

    function omadaFetchSites() {
        ajaxCall("/api/omada/service/sites", {}, function (data, status) {
            $("#sitesAct").prop('disabled', false);
            var links = $("#omada_sites_links");
            links.empty();
            if (data && data.status === 'ok') {
                var sites = data.sites || [];
                $.each(sites, function (i, s) {
                    $('<a href="#" class="omada-site-link" style="margin-right:8px; cursor:pointer;">')
                        .text(s.name)
                        .attr('data-id', s.id)
                        .attr('data-name', s.name)
                        .appendTo(links);
                });
                if (sites.length === 1) {
                    omadaSelectSite(sites[0].id, sites[0].name);
                    omadaStatus("{{ lang._('Login OK. One site found and selected:') }} " + sites[0].name, 'ok');
                } else {
                    omadaStatus("{{ lang._('Login OK. Found') }} " + sites.length +
                        " {{ lang._('sites - click one below the Site field.') }}", 'ok');
                }
            } else {
                omadaStatus("{{ lang._('Login failed:') }} " + (data ? data.message : 'unknown'), 'err');
            }
        });
    }

    $(document).ready(function () {
        mapDataToFormUI({ 'frm_GeneralSettings': '/api/omada/settings/get' }).done(function () {
            formatTokenizersUI();
            $('.selectpicker').selectpicker('refresh');

            // inline test buttons
            omadaInlineButton('omada.general.controller_url', 'probeAct',
                "{{ lang._('Test') }}", "{{ lang._('Test controller / detect omadacId') }}", omadaProbe);
            omadaInlineButton('omada.general.client_secret', 'sitesAct',
                "{{ lang._('Test') }}", "{{ lang._('Authenticate and load sites') }}", omadaLoadSites);

            // clickable site list directly below the Site ID input (same cell,
            // so it does not create an empty striped table row)
            $("#omada\\.general\\.site_id").closest('td')
                .append('<div id="omada_sites_links" style="margin-top:6px;"></div>');
        });

        // delegated click handler for the dynamic site links
        $(document).on('click', '.omada-site-link', function (e) {
            e.preventDefault();
            omadaSelectSite($(this).attr('data-id'), $(this).attr('data-name'));
            omadaStatus("{{ lang._('Selected site:') }} " + $(this).attr('data-name'), 'ok');
        });

        $("#saveAct").click(function () {
            saveFormToEndpoint('/api/omada/settings/set', 'frm_GeneralSettings', function () {
                omadaStatus("{{ lang._('Settings saved.') }}", 'ok');
            }, true);
        });

        $("#syncAct").click(function () {
            omadaStatus("{{ lang._('Running sync...') }}", 'muted');
            $("#syncAct").prop('disabled', true);
            ajaxCall("/api/omada/service/sync", {}, function (data, status) {
                $("#syncAct").prop('disabled', false);
                if (data && data.status === 'ok') {
                    if (data.message) {
                        omadaStatus("{{ lang._('Sync:') }} " + data.message, 'ok');
                    } else {
                        var msg = "{{ lang._('Sync done.') }} " +
                            "{{ lang._('names') }}: " + data.names_found +
                            " (" + data.names_updated + " {{ lang._('updated') }})";
                        if (data.errors > 0) {
                            msg += ", {{ lang._('errors') }}: " + data.errors;
                        }
                        omadaStatus(msg, data.errors > 0 ? 'err' : 'ok');
                    }
                } else {
                    omadaStatus("{{ lang._('Sync failed:') }} " + (data ? data.message : 'unknown'), 'err');
                }
            });
        });
    });
</script>

<div class="content-box">
    {{ partial("layout_partials/base_form",['fields':generalForm,'id':'frm_GeneralSettings']) }}

    <div class="col-md-12">
        <hr/>
        <button class="btn btn-primary" id="saveAct" type="button">
            <b>{{ lang._('Save') }}</b>
        </button>
        <button class="btn btn-default" id="syncAct" type="button">
            <i class="fa fa-refresh"></i> {{ lang._('Sync now') }}
        </button>
        <p id="omada_status" class="text-muted" style="margin-top:10px;">&nbsp;</p>
    </div>
</div>
