# ---------------------------------------------------------------------------
# Live Minutes - BigBlueButton nginx snippet. install-bbb.sh fills in the two
# placeholders and installs it as /etc/bigbluebutton/nginx/live-minutes.nginx
# (BigBlueButton's server block includes every *.nginx file in that folder).
#
# Every request under /bigbluebutton/live-minutes/ is first checked by bbb-web:
# the caller's session token must belong to a participant of a running meeting.
# bbb-web answers with the verified identity, which is forwarded to the Live
# Minutes server together with a shared key. Nothing else reaches the server.
#   __BACKEND__  e.g. http://127.0.0.1:8125
#   __KEY__      the proxy key (same value as auth.proxy_key in config.yaml)
# ---------------------------------------------------------------------------

location = /_live_minutes_auth {
    internal;
    proxy_pass http://127.0.0.1:8090/bigbluebutton/connection/checkGraphqlAuthorization;
    proxy_pass_request_body off;
    proxy_set_header Content-Length "";
    proxy_set_header X-Original-URI $request_uri;
    # never "OPTIONS": bbb-web lets OPTIONS through unauthenticated (CORS preflight)
    proxy_set_header X-Original-Method GET;
    proxy_set_header X-Session-Token $live_minutes_token;
}

location = /bigbluebutton/live-minutes/health {
    proxy_pass __BACKEND__/health;
}

location ^~ /bigbluebutton/live-minutes/ {
    # read in the rewrite phase, used by the auth sub-request above
    set $live_minutes_token $arg_sessionToken;
    auth_request /_live_minutes_auth;
    auth_request_set $lm_user    $upstream_http_user_id;
    auth_request_set $lm_name    $upstream_http_user_name;
    auth_request_set $lm_meeting $upstream_http_meeting_id;
    auth_request_set $lm_ext     $upstream_http_meeting_external_id;
    auth_request_set $lm_mname   $upstream_http_meeting_name;
    auth_request_set $lm_mod     $upstream_http_user_is_moderator;
    auth_request_set $lm_online  $upstream_http_user_currently_online;

    proxy_pass __BACKEND__/;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $http_connection;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Host $host;
    proxy_set_header Origin $http_origin;
    proxy_set_header Cookie "";
    proxy_set_header X-LM-Proxy-Key __KEY__;
    proxy_set_header X-BBB-User-Id $lm_user;
    proxy_set_header X-BBB-User-Name $lm_name;
    proxy_set_header X-BBB-Meeting-Id $lm_meeting;
    proxy_set_header X-BBB-Meeting-Ext-Id $lm_ext;
    proxy_set_header X-BBB-Meeting-Name $lm_mname;
    proxy_set_header X-BBB-User-Moderator $lm_mod;
    proxy_set_header X-BBB-User-Online $lm_online;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
    proxy_buffering off;
    client_max_body_size 1m;
}
