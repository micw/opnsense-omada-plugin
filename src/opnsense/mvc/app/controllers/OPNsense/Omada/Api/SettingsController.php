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

use OPNsense\Base\ApiMutableModelControllerBase;
use OPNsense\Core\Backend;
use OPNsense\Core\Config;
use OPNsense\Cron\Cron;

/**
 * Generic get/set for the Omada model plus automatic management of the
 * scheduled-sync cron job (driven by the "interval" option).
 *   GET  /api/omada/settings/get
 *   POST /api/omada/settings/set
 */
class SettingsController extends ApiMutableModelControllerBase
{
    protected static $internalModelName = 'omada';
    protected static $internalModelClass = 'OPNsense\Omada\Omada';

    // interval option -> [minutes, hours] cron fields
    private static $schedule = [
        'm5' => ['*/5', '*'],
        'm15' => ['*/15', '*'],
        'm30' => ['*/30', '*'],
        'h1' => ['0', '*'],
        'h6' => ['0', '*/6'],
        'd1' => ['0', '0'],
    ];

    public function setAction()
    {
        $result = parent::setAction();
        if (isset($result['result']) && $result['result'] === 'saved') {
            $this->syncCronJob();
        }
        return $result;
    }

    /**
     * Create, update or remove the "omada sync" cron job to match the saved
     * settings. The job is identified by its origin so we never duplicate it.
     */
    private function syncCronJob()
    {
        $mdl = $this->getModel();
        $interval = (string)$mdl->general->interval;
        $wanted = (string)$mdl->general->enabled === '1'
            && isset(self::$schedule[$interval]);

        $cron = new Cron();
        $existing_uuid = null;
        foreach ($cron->jobs->job->iterateItems() as $uuid => $node) {
            if ((string)$node->origin === 'omada') {
                $existing_uuid = $uuid;
                break;
            }
        }

        if ($wanted) {
            $job = $existing_uuid === null
                ? $cron->jobs->job->Add()
                : $cron->getNodeByReference('jobs.job.' . $existing_uuid);
            list($minutes, $hours) = self::$schedule[$interval];
            $job->origin = 'omada';
            $job->enabled = '1';
            $job->minutes = $minutes;
            $job->hours = $hours;
            $job->days = '*';
            $job->months = '*';
            $job->weekdays = '*';
            $job->who = 'root';
            $job->command = 'omada sync';
            $job->parameters = '';
            $job->description = 'Omada client sync';
        } elseif ($existing_uuid !== null) {
            $cron->jobs->job->del($existing_uuid);
        } else {
            return; // nothing to do
        }

        $cron->serializeToConfig();
        Config::getInstance()->save();
        (new Backend())->configdRun('template reload OPNsense/Cron');
    }
}
