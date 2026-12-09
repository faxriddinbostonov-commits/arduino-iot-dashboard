pipeline {
    agent any

    triggers {
        pollSCM('* * * * *')
    }

    environment {
        IMAGE_NAME = "arduino-iot-dashboard"
        CONTAINER_NAME = "arduino-iot-dashboard-app"
    }

    stages {
        stage('1. Retrieve from GitHub') {
            steps {
                checkout scm
            }
        }

        stage('2. Validate Python Syntax') {
            steps {
                sh 'python3 -m py_compile app.py mqtt_service.py test_app.py'
            }
        }

        stage('3. Execute Automated Tests') {
            steps {
                sh '''
                    python3 -m venv .venv || pip install --break-system-packages -r requirements.txt
                    if [ -f ".venv/bin/pytest" ]; then
                        .venv/bin/pip install -q -r requirements.txt
                        .venv/bin/pytest -v
                    else
                        pytest -v
                    fi
                '''
            }
        }

        stage('4. Build Docker Image') {
            steps {
                sh "docker build -t ${IMAGE_NAME}:latest ."
            }
        }

        stage('5. Deploy Application') {
            steps {
                sh """
                    docker stop ${CONTAINER_NAME} || true
                    docker rm ${CONTAINER_NAME} || true
                    docker run -d --name ${CONTAINER_NAME} --restart unless-stopped -p 5000:5000 ${IMAGE_NAME}:latest
                """
            }
        }

        stage('6. Verify Application Availability') {
            steps {
                sh """
                    sleep 3
                    python3 -c "import urllib.request; assert urllib.request.urlopen('http://localhost:5000/').status == 200; assert urllib.request.urlopen('http://localhost:5000/api/data').status == 200; print('Deployment verified successfully!')"
                """
            }
        }
    }
}
