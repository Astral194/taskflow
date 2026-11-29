pipeline {
    agent { label 'taskflow-build' }

    options {
        disableConcurrentBuilds()
        skipDefaultCheckout()
        disableRestartFromStage()
        timeout(time: 40, unit: 'MINUTES')
    }

    triggers {
        pollSCM('H/5 * * * *')
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.COMMIT_SHA = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
                    env.LOCAL_IMAGE = "taskflow-ci:${env.COMMIT_SHA}"
                }
                sh '''
                    if [ -n "$TASKFLOW_GHCR_IMAGE" ]; then
                        printf '%s\\n' "$TASKFLOW_GHCR_IMAGE" |
                            grep -Eq '^ghcr[.]io/[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*$'
                    fi
                    if [ "$TASKFLOW_DEPLOY_ENABLED" = true ]; then
                        : "${TASKFLOW_GHCR_IMAGE:?Set TASKFLOW_GHCR_IMAGE}"
                        if [ "$TASKFLOW_DEPLOY_MODE" != wsl ]; then
                            : "${TASKFLOW_DEPLOY_HOST:?Set TASKFLOW_DEPLOY_HOST}"
                            : "${TASKFLOW_BASE_URL:?Set TASKFLOW_BASE_URL}"
                        fi
                    fi
                '''
                stash name: 'load-plan', includes: 'load/**,scripts/__init__.py,scripts/load_test.py,scripts/smoke.py'
            }
        }

        stage('Lint') {
            steps {
                sh '''
                    python3.12 -m venv .venv
                    .venv/bin/pip install -r requirements-dev.txt
                    .venv/bin/ruff check .
                    .venv/bin/ruff format --check .
                '''
            }
        }

        stage('Tests') {
            steps {
                sh '.venv/bin/python -m pytest --junitxml=pytest-report.xml'
            }
            post {
                always {
                    junit 'pytest-report.xml'
                }
            }
        }

        stage('Build') {
            steps {
                sh '''
                    docker build --pull \
                        --label "org.opencontainers.image.revision=$COMMIT_SHA" \
                        --tag "$LOCAL_IMAGE" .
                '''
            }
        }

        stage('Trivy') {
            steps {
                sh '''
                    rm -f trivy.json
                    image_archive="$(mktemp)"
                    trap 'rm -f -- "$image_archive"' EXIT
                    docker save "$LOCAL_IMAGE" > "$image_archive"
                    scan_status=0
                    docker run --rm -i --entrypoint /bin/sh ghcr.io/aquasecurity/trivy:0.76.2 -c '
                        cat > /tmp/image.tar &&
                        exec trivy image --input /tmp/image.tar --scanners vuln,secret \
                            --severity HIGH,CRITICAL --format json
                    ' < "$image_archive" > trivy.json || scan_status=$?
                    if [ ! -s trivy.json ]; then rm -f trivy.json; fi
                    if [ "$scan_status" -ne 0 ]; then exit "$scan_status"; fi
                    .venv/bin/python scripts/check_trivy.py trivy.json
                '''
            }
            post {
                always {
                    archiveArtifacts artifacts: 'trivy.json', allowEmptyArchive: true
                }
            }
        }

        stage('Compose and backup') {
            steps {
                sh '''
                    set +x
                    export TASKFLOW_IMAGE="$LOCAL_IMAGE"
                    export COMPOSE_PROJECT_NAME="taskflow-ci-$(printf '%s' "$BUILD_TAG" | sha256sum | cut -c1-16)"
                    export POSTGRES_PASSWORD="$(.venv/bin/python -c 'import secrets; print(secrets.token_hex(24))')"
                    export GRAFANA_ADMIN_PASSWORD="$(.venv/bin/python -c 'import secrets; print(secrets.token_hex(24))')"
                    export API_PORT=0 PROMETHEUS_PORT=0 GRAFANA_PORT=0
                    compose() { docker compose -f docker-compose.yml "$@"; }
                    trap 'compose logs --no-color > compose.log 2>&1 || true; compose down -v || true' EXIT
                    compose config --quiet
                    compose up -d --no-build --wait --wait-timeout 180
                    sh scripts/check_stack.sh
                '''
            }
            post {
                always {
                    archiveArtifacts artifacts: 'compose.log', allowEmptyArchive: true
                }
            }
        }

        stage('Publish to GHCR') {
            when { expression { env.TASKFLOW_GHCR_IMAGE?.trim() } }
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'taskflow-ghcr-push',
                    usernameVariable: 'GHCR_USER',
                    passwordVariable: 'GHCR_TOKEN'
                )]) {
                    sh '''
                        set +x
                        export DOCKER_CONFIG="$(mktemp -d)"
                        trap 'rm -rf -- "$DOCKER_CONFIG"' EXIT
                        printf '%s\\n' "$GHCR_TOKEN" |
                            docker login ghcr.io -u "$GHCR_USER" --password-stdin
                        release_image="$TASKFLOW_GHCR_IMAGE:$COMMIT_SHA"
                        docker tag "$LOCAL_IMAGE" "$release_image"
                        platform="$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$LOCAL_IMAGE")"
                        docker push --platform "$platform" "$release_image"
                    '''
                }
            }
        }

        stage('Deploy') {
            when { expression { env.TASKFLOW_DEPLOY_ENABLED == 'true' && env.TASKFLOW_DEPLOY_MODE != 'wsl' } }
            steps {
                withCredentials([
                    sshUserPrivateKey(
                        credentialsId: 'taskflow-deploy-ssh',
                        keyFileVariable: 'DEPLOY_KEY',
                        usernameVariable: 'DEPLOY_USER'
                    ),
                    file(credentialsId: 'taskflow-known-hosts', variable: 'SSH_KNOWN_HOSTS'),
                    file(credentialsId: 'taskflow-staging-env', variable: 'STAGING_ENV'),
                    usernamePassword(
                        credentialsId: 'taskflow-ghcr-pull',
                        usernameVariable: 'GHCR_PULL_USER',
                        passwordVariable: 'GHCR_PULL_TOKEN'
                    )
                ]) {
                    sh 'bash scripts/jenkins_deploy.sh'
                }
            }
        }

        stage('Deploy to WSL') {
            when {
                expression { env.TASKFLOW_DEPLOY_ENABLED == 'true' && env.TASKFLOW_DEPLOY_MODE == 'wsl' }
            }
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'taskflow-ghcr-push',
                    usernameVariable: 'GHCR_USER',
                    passwordVariable: 'GHCR_TOKEN'
                )]) {
                    sh 'bash scripts/jenkins_deploy_wsl.sh'
                }
            }
        }


        stage('Smoke') {
            when { expression { env.TASKFLOW_DEPLOY_ENABLED == 'true' } }
            steps {
                sh '''
                    if [ "$TASKFLOW_DEPLOY_MODE" = wsl ]; then
                        release="$HOME/taskflow-wsl/current"
                        TASKFLOW_IMAGE="$(cat "$release/.image")" docker compose \
                            --env-file "$HOME/taskflow-wsl/.env" -p taskflow-wsl \
                            -f "$release/docker-compose.yml" exec -T api \
                            python - http://127.0.0.1:8000 < scripts/smoke.py
                    else
                        .venv/bin/python scripts/smoke.py "$TASKFLOW_BASE_URL"
                    fi
                '''
            }
        }

        stage('Load in WSL') {
            when {
                expression {
                    env.TASKFLOW_DEPLOY_ENABLED == 'true' &&
                        env.TASKFLOW_DEPLOY_MODE == 'wsl' && env.TASKFLOW_WSL_JMETER?.trim()
                }
            }
            steps {
                sh '''
                    .venv/bin/python -m scripts.load_test "${TASKFLOW_BASE_URL:-http://127.0.0.1:8001}" \
                        --jmeter "$TASKFLOW_WSL_JMETER" --output "load-results/$BUILD_NUMBER"
                '''
            }
            post {
                always {
                    archiveArtifacts artifacts: "load-results/${env.BUILD_NUMBER}/**", allowEmptyArchive: true
                }
            }
        }

        stage('Load') {
            when {
                beforeAgent true
                expression { env.TASKFLOW_DEPLOY_ENABLED == 'true' && env.TASKFLOW_DEPLOY_MODE != 'wsl' }
            }
            agent { label 'taskflow-load && !taskflow-build' }
            steps {
                dir("run-${env.BUILD_NUMBER}") {
                    unstash 'load-plan'
                    sh 'python3.12 -m scripts.load_test "$TASKFLOW_BASE_URL"'
                }
            }
            post {
                always {
                    archiveArtifacts artifacts: "run-${env.BUILD_NUMBER}/load-results/**", allowEmptyArchive: true
                }
            }
        }
    }
}
