import { PrismaClient } from '@prisma/client';

let prismaInstance: PrismaClient | null = null;

export function getPrismaClient(): PrismaClient {
  if (!prismaInstance) {
    prismaInstance = new PrismaClient();
  }
  return prismaInstance;
}

export function setPrismaClient(client: any): void {
  prismaInstance = client;
}

export async function disconnectPrisma(): Promise<void> {
  if (prismaInstance && typeof prismaInstance.$disconnect === 'function') {
    await prismaInstance.$disconnect();
  }
}
