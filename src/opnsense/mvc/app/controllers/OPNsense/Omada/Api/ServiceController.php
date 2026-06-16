<?php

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

namespace OPNsense\Omada\Api;

use OPNsense\Base\ApiControllerBase;
use OPNsense\Core\Backend;
use OPNsense\Omada\Omada;

/**
 * Helper actions for the setup wizard and dashboard widget. Each action shells
 * out to the omada_cli.py backend through configd and returns its JSON verbatim.
 *
 * Only "probe" takes (non-secret) values from the POST body so the controller
 * URL can be tested before saving; "sites", "sync" and "overview" read the
 * saved configuration, so credentials are never passed on the command line.
 */
class ServiceController extends ApiControllerBase
{
    private function cfg($key, $postKey)
    {
        $val = $this->request->getPost($postKey, 'string', null);
        if ($val === null || $val === '') {
            $mdl = new Omada();
            $val = (string)$mdl->general->$key;
        }
        return (string)$val;
    }

    private function run($action, $params)
    {
        $backend = new Backend();
        $raw = trim($backend->configdpRun('omada ' . $action, $params));
        $decoded = json_decode($raw, true);
        if ($decoded === null) {
            return ['status' => 'error', 'message' => 'backend error', 'raw' => $raw];
        }
        return $decoded;
    }

    /**
     * Query GET {url}/api/info to validate the controller and discover the omadacId.
     */
    public function probeAction()
    {
        if (!$this->request->isPost()) {
            return ['status' => 'error', 'message' => 'POST required'];
        }
        $url = $this->cfg('controller_url', 'controller_url');
        $verify = $this->cfg('verify_tls', 'verify_tls') === '1' ? '1' : '0';
        return $this->run('probe', [$url, $verify]);
    }

    /**
     * Authenticate via client_credentials and list the available sites. Reads
     * the saved configuration (the UI saves before calling this), so no
     * credentials are passed on the command line.
     */
    public function sitesAction()
    {
        if (!$this->request->isPost()) {
            return ['status' => 'error', 'message' => 'POST required'];
        }
        return $this->run('sites', []);
    }

    /**
     * Run the lease->controller sync once, using the saved configuration.
     */
    public function syncAction()
    {
        if (!$this->request->isPost()) {
            return ['status' => 'error', 'message' => 'POST required'];
        }
        return $this->run('sync', []);
    }

    /**
     * Site overview for the dashboard widget (GET, read-only).
     */
    public function overviewAction()
    {
        return $this->run('overview', []);
    }
}
